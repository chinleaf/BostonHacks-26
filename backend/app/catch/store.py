"""All SQL for POST /catch: catches rows, ledger rows, and the response built from them.

One clock: every timestamp written here is the `now` the router read from get_feed().now().
SQL now() is never used in this module (invariant 1; replay mode depends on it).

Tier frozen at catch time (invariant 5): an accepted catch copies cars.tier into
catches.tier_at_catch when it is inserted, and both its coins and its response read that
copy, never the current cars row. Nothing here ever UPDATEs catches or coin_ledger.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.catch.verify import StationContext
from app.core.types import COINS, CatchRequest, PriorCatch, Tier, TrainObservation, Verdict

# Copied once from contract/examples/catch_rejected_FEED_STALE.json; a test byte-compares it.
FEED_STALE_MESSAGE = "MBTA data is delayed. Try again in a moment."

Row = dict[str, Any]


async def _one(conn: psycopg.AsyncConnection, query: str, params: Any) -> Row | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, params)
        return await cur.fetchone()


async def lock_user(conn: psycopg.AsyncConnection, user_id: int) -> None:
    """Serialize one user's catches for the rest of the transaction."""
    await conn.execute("select pg_advisory_xact_lock(%s)", (user_id,))


async def find_by_key(conn: psycopg.AsyncConnection, key: UUID) -> Row | None:
    return await _one(conn, "select * from catches where idempotency_key = %s", (key,))


async def get_catch(conn: psycopg.AsyncConnection, catch_id: int) -> Row:
    row = await _one(conn, "select * from catches where id = %s", (catch_id,))
    assert row is not None
    return row


async def car_exists(conn: psycopg.AsyncConnection, label: str) -> bool:
    # Exact label as sent: leading zeros matter.
    return await _one(conn, "select 1 as ok from cars where label = %s", (label,)) is not None


async def accepted_priors(
    conn: psycopg.AsyncConnection, user_id: int, since: datetime
) -> list[PriorCatch]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """
            select server_ts, fix_ts, car_label, lat, lon, vehicle_id, trip_id
            from catches
            where user_id = %s and verdict = 'accepted' and server_ts >= %s
            order by server_ts
            """,
            (user_id, since),
        )
        rows = await cur.fetchall()
    return [
        PriorCatch(
            server_ts=r["server_ts"],
            fix_ts=r["fix_ts"],
            car_label=r["car_label"],
            lat=r["lat"],
            lon=r["lon"],
            accepted=True,
            vehicle_id=r["vehicle_id"],
            trip_id=r["trip_id"],
        )
        for r in rows
    ]


async def car_line(conn: psycopg.AsyncConnection, label: str) -> str | None:
    row = await _one(conn, "select line from cars where label = %s", (label,))
    return None if row is None else row["line"]


async def has_accepted(conn: psycopg.AsyncConnection, user_id: int, car_label: str) -> bool:
    row = await _one(
        conn,
        "select 1 as ok from catches"
        " where user_id = %s and car_label = %s and verdict = 'accepted' limit 1",
        (user_id, car_label),
    )
    return row is not None


async def insert_catch(
    conn: psycopg.AsyncConnection,
    user_id: int,
    req: CatchRequest,
    verdict: Verdict,
    now: datetime,
    is_discovery: bool,
    context: StationContext | None = None,
    player_station_id: str | None = None,
) -> int | None:
    """Insert the catch. Returns its id, or None if the idempotency key already exists."""
    row = await _one(
        conn,
        """
        insert into catches (
          user_id, car_label, idempotency_key, lat, lon, accuracy_m, fix_ts, server_ts,
          is_simulated, verdict, reason, vehicle_id, trip_id, station_id, min_distance_m,
          tier_at_catch, is_discovery, nearest_station_id, train_here, matched_station_id
        ) values (
          %(user_id)s, %(car_label)s, %(key)s, %(lat)s, %(lon)s, %(accuracy_m)s, %(fix_ts)s,
          %(server_ts)s, %(is_simulated)s, %(verdict)s, %(reason)s, %(vehicle_id)s,
          %(trip_id)s, %(station_id)s, %(min_distance_m)s,
          -- tier frozen at catch time; NULL for rejects and for unranked cars
          case when %(accepted)s then (select tier from cars where label = %(car_label)s) end,
          %(is_discovery)s, %(nearest_station_id)s, %(train_here)s, %(matched_station_id)s
        )
        on conflict (idempotency_key) do nothing
        returning id
        """,
        {
            "user_id": user_id,
            "car_label": req.car_label,
            "key": req.idempotency_key,
            "lat": req.lat,
            "lon": req.lon,
            "accuracy_m": req.accuracy_m,
            "fix_ts": req.fix_ts,
            "server_ts": now,
            "is_simulated": req.is_simulated,
            "accepted": verdict.accepted,
            "verdict": "accepted" if verdict.accepted else "rejected",
            "reason": verdict.reason.value if verdict.reason else None,
            "vehicle_id": verdict.vehicle_id,
            "trip_id": verdict.trip_id,
            # B9: an accepted catch is labelled with the player's station when there is one;
            # the train's matched station is kept in matched_station_id. Rejects unchanged.
            "station_id": (player_station_id or verdict.station_id)
            if verdict.accepted
            else verdict.station_id,
            "matched_station_id": verdict.station_id if verdict.accepted else None,
            "min_distance_m": verdict.min_distance_m,
            "is_discovery": is_discovery,
            # B8: NULL unless the router computed a context for this reject
            "nearest_station_id": context.nearest_station_id if context else None,
            "train_here": context.train_here if context else None,
        },
    )
    return None if row is None else row["id"]


def coins_for(tier: str | None) -> int:
    """Base coins for a tier; an unranked car (tier NULL) pays Common."""
    return COINS[Tier(tier)] if tier is not None else COINS[Tier.COMMON]


async def insert_ledger(
    conn: psycopg.AsyncConnection, user_id: int, catch_id: int, is_discovery: bool, now: datetime
) -> None:
    """Accepted catches only: base, plus 2x base on a discovery (3x total).

    base = COINS of the catch's frozen tier_at_catch; an unranked car pays Common.
    """
    row = await _one(conn, "select tier_at_catch from catches where id = %s", (catch_id,))
    base = coins_for(row["tier_at_catch"])
    rows = [(user_id, catch_id, "catch", base, now)]
    if is_discovery:
        rows.append((user_id, catch_id, "discovery", 2 * base, now))
    async with conn.cursor() as cur:
        await cur.executemany(
            "insert into coin_ledger (user_id, catch_id, source, delta, ts)"
            " values (%s, %s, %s, %s, %s)",
            rows,
        )


def _iso_z(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def build_response(conn: psycopg.AsyncConnection, row: Row, replay: bool) -> dict:
    """The catch response, identical for a fresh catch and for any retry of it.

    Keys and order follow contract/examples/catch_accepted.json. min_distance_m is never
    exposed: it would hand cheaters an oracle.
    """
    accepted = row["verdict"] == "accepted"
    line = tier = tier_provisional = station_id = station_name = None
    coins = 0
    if accepted:
        tier = row["tier_at_catch"]  # frozen at catch time, never the current cars.tier
        car = await _one(
            conn, "select line, tier_provisional from cars where label = %s", (row["car_label"],)
        )
        if car is not None:
            line, tier_provisional = car["line"], car["tier_provisional"]
        total = await _one(
            conn,
            "select coalesce(sum(delta), 0)::int as total from coin_ledger where catch_id = %s",
            (row["id"],),
        )
        coins = total["total"]
        station_id = row["station_id"]
        if station_id is not None:
            st = await _one(
                conn, "select name from stations where stop_id = %s limit 1", (station_id,)
            )
            station_name = st["name"] if st else None
    body = {
        "verdict": row["verdict"],
        "reason": row["reason"],
        "catch_id": row["id"],
        "car_label": row["car_label"],
        "line": line,
        "tier": tier,
        "tier_provisional": tier_provisional,
        "coins_awarded": coins,
        "is_discovery": bool(row["is_discovery"]) if accepted else False,
        "station_id": station_id,
        "station_name": station_name,
        "server_ts": _iso_z(row["server_ts"]),
        "replay": replay,
    }
    if row.get("train_here") is not None:  # B8, appended after replay (E1); else omitted
        body["nearest_station_id"] = row["nearest_station_id"]
        body["train_here"] = row["train_here"]
    return body


async def fetch_nearby_observations(
    conn: psycopg.AsyncConnection, parent_ids: set[str], since: datetime, until: datetime
) -> list[TrainObservation]:
    """Every observation in [since, until] whose stop belongs to one of these parent stations.

    B8 needs "any train at this station", which the frozen FeedReader can't answer (and an
    UNKNOWN_CAR has no car for trains_with_car), so this reads the table the single writer
    fills. Grouped like A's LiveFeed: one observation per (ts, vehicle, trip, route, stop,
    status, lat, lon), with its car labels. `exists`, not a join, because a parent serving
    two lines has two stations rows. Callers pass both bounds; SQL now() is never used.
    """
    if not parent_ids:
        return []
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """
            select o.ts, o.vehicle_id, o.trip_id, o.route_id, o.stop_id, o.current_status,
                   o.lat, o.lon, array_agg(o.car_label order by o.car_label) as car_labels
            from car_observations o
            where o.ts between %(since)s and %(until)s
              and exists (
                select 1 from stations s
                where s.stop_id = o.stop_id
                  and coalesce(s.parent_stop_id, s.stop_id) = any(%(parents)s)
              )
            group by o.ts, o.vehicle_id, o.trip_id, o.route_id, o.stop_id, o.current_status,
                     o.lat, o.lon
            order by o.ts, o.vehicle_id
            """,
            {"since": since, "until": until, "parents": sorted(parent_ids)},
        )
        rows = await cur.fetchall()
    return [
        TrainObservation(
            ts=r["ts"],
            vehicle_id=r["vehicle_id"],
            trip_id=r["trip_id"],
            route_id=r["route_id"],
            stop_id=r["stop_id"],
            current_status=r["current_status"],
            lat=r["lat"],
            lon=r["lon"],
            car_labels=tuple(r["car_labels"]),
        )
        for r in rows
    ]
