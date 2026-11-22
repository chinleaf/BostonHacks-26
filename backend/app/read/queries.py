"""SQL for /me, /dex and /cars/{label}. Plain psycopg 3, parameters only, no ORM.

Rules (CLAUDE.md invariants 3 and 4):
- coins are always a coin_ledger sum, never derived from catches;
- only verdict = 'accepted' catches count as discoveries or rides.
"""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
from psycopg.rows import dict_row

from app.core.types import Line

ME_SQL = """
select u.id as user_id,
       u.handle,
       (select coalesce(sum(l.delta), 0)::int
          from coin_ledger l
         where l.user_id = u.id) as coins,
       (select count(distinct c.car_label)::int
          from catches c
         where c.user_id = u.id and c.verdict = 'accepted') as cars_discovered,
       (select count(*)::int
          from catches c
         where c.user_id = u.id and c.verdict = 'accepted') as times_ridden
  from users u
 where u.id = %(user_id)s
"""

DEX_SQL = """
select k.label,
       k.series,
       k.tier,
       k.tier_provisional,
       r.rides is not null as caught,
       r.rides as times_ridden,
       r.last_ridden_at
  from cars k
  left join (
        select c.car_label, count(*)::int as rides, max(c.server_ts) as last_ridden_at
          from catches c
         where c.user_id = %(user_id)s and c.verdict = 'accepted'
         group by c.car_label
       ) r on r.car_label = k.label
 where k.line = %(line)s
 order by k.series, k.label
"""

CAR_SQL = """
select k.label,
       k.line,
       k.series,
       k.tier,
       k.tier_provisional,
       (select count(*)::int
          from catches c
         where c.user_id = %(user_id)s and c.car_label = k.label
           and c.verdict = 'accepted') as rides
  from cars k
 where k.label = %(label)s
"""

# First accepted catch. A parent station can have one stations row per line (Downtown
# Crossing: red and orange), so the name comes from a single-row lateral, never a plain join.
FIRST_CATCH_SQL = """
select c.station_id,
       s.name as station_name,
       c.server_ts
  from catches c
  left join lateral (
        select st.name
          from stations st
         where st.stop_id = c.station_id
         order by (st.line = %(line)s) desc, st.line
         limit 1
       ) s on true
 where c.user_id = %(user_id)s and c.car_label = %(label)s and c.verdict = 'accepted'
 order by c.server_ts, c.id
 limit 1
"""


def iso_z(ts: datetime | None) -> str | None:
    """Contract timestamp: ISO 8601 UTC, 'Z' suffix, no fractional seconds."""
    if ts is None:
        return None
    return ts.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


async def fetch_me(conn: psycopg.AsyncConnection, user_id: int) -> dict | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(ME_SQL, {"user_id": user_id})
        return await cur.fetchone()


async def fetch_dex(conn: psycopg.AsyncConnection, user_id: int, line: Line) -> dict:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(DEX_SQL, {"user_id": user_id, "line": line.value})
        rows = await cur.fetchall()
    cars = [
        {
            "label": r["label"],
            "series": r["series"],
            "tier": r["tier"],
            "tier_provisional": r["tier_provisional"],
            "caught": r["caught"],
            "times_ridden": r["times_ridden"],  # None when uncaught: no ride stats
            # Optional (C11): server_ts of the caller's latest accepted catch; None when uncaught.
            "last_ridden_at": iso_z(r["last_ridden_at"]) if r["last_ridden_at"] else None,
        }
        for r in rows
    ]
    return {
        "line": line.value,
        "total_count": len(cars),
        "caught_count": sum(1 for c in cars if c["caught"]),
        "cars": cars,
    }


async def fetch_car(conn: psycopg.AsyncConnection, user_id: int, label: str) -> dict | None:
    """None if the label is not in cars."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(CAR_SQL, {"user_id": user_id, "label": label})
        car = await cur.fetchone()
        if car is None:
            return None
        first = None
        if car["rides"]:
            await cur.execute(
                FIRST_CATCH_SQL, {"user_id": user_id, "label": label, "line": car["line"]}
            )
            row = await cur.fetchone()
            if row is not None:
                first = {
                    "station_id": row["station_id"],
                    "station_name": row["station_name"],
                    "server_ts": iso_z(row["server_ts"]),
                }
    caught = car["rides"] > 0
    return {
        "label": car["label"],
        "line": car["line"],
        "series": car["series"],
        "tier": car["tier"],
        "tier_provisional": car["tier_provisional"],
        "caught": caught,
        "times_ridden": car["rides"] if caught else None,
        "first_catch": first,
    }
