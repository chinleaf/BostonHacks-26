"""D1 read-side seed: raw SQL inserts only, no app code (COINS is a frozen constant table).

`seed(conn)` inserts into empty tables and returns {"users": {handle: id}}. The caller owns
truncation (tests/read/conftest.py). `python -m tests.fixtures.seed.seed` seeds DATABASE_URL.

All local times are America/New_York, stored as UTC. November 2026 is EST (UTC-5): DST
ended 2026-11-01.

FIXED NOW for tests: Wed 2026-11-25 10:00 local = 2026-11-25T15:00:00Z
  service day  = Wed 2026-11-25, window_start 2026-11-25T08:00:00Z (Wed 03:00 local)
  service week = Mon 2026-11-23, window_start 2026-11-23T08:00:00Z (Mon 03:00 local)
EARLIER NOW for the day-boundary test: Wed 2026-11-25 02:55 local = 2026-11-25T07:55:00Z
  service day  = Tue 2026-11-24, window_start 2026-11-24T08:00:00Z

=============================================================================================
CARS (tier is the CURRENT cars.tier; series = first two chars of label)
  label line   series tier       provisional
  1501  red    15     common     false   <- was 'uncommon' when alice caught it (A2): frozen
  1502  red    15     uncommon   false
  1704  red    17     rare       true
  1705  red    17     common     true
  1812  red    18     epic       false   <- carol has ONLY a rejected catch of it
  1901  red    19     null       true    <- unranked; pays Common
  1201  orange 12     common     false
  1202  orange 12     uncommon   true
  1403  orange 14     rare       false
  1404  orange 14     common     true
  1410  orange 14     epic       false   <- nobody catches it
  1411  orange 14     legendary  true    <- nobody catches it

STATIONS (parent rows): place-pktrm Park Street (red); place-dwnxg Downtown Crossing (red AND
orange: two rows, same stop_id); place-sstat South Station (red); place-state State (orange).

CATCHES (local time -> UTC; ledger = catch row [+ discovery row 2x base on first catch])
  id  user  car   local                 UTC                    tier_at_catch  ledger    station
  A1  alice 1704  Sun 11-22 23:00       2026-11-23T04:00:00Z   rare      40+80=120  place-pktrm
  A2  alice 1501  Mon 11-23 03:10       2026-11-23T08:10:00Z   uncommon  20+40= 60  place-dwnxg
  A3  alice 1704  Wed 11-25 03:05       2026-11-25T08:05:00Z   rare      40 (repeat) place-sstat
  A4  alice 1201  Wed 11-25 08:00       2026-11-25T13:00:00Z   common    10+20= 30  place-state
  B0  bob   1404  Sun 11-15 12:00       2026-11-15T17:00:00Z   common    10+20= 30  place-dwnxg
  B1  bob   1403  Tue 11-24 12:00       2026-11-24T17:00:00Z   rare      40+80=120  place-state
  B2  bob   1202  Wed 11-25 02:50       2026-11-25T07:50:00Z   uncommon  20+40= 60  place-dwnxg
  B3  bob   1403  Wed 11-25 07:45       2026-11-25T12:45:00Z   rare      40 (repeat) place-dwnxg
  C1  carol 1705  Mon 11-16 12:00       2026-11-16T17:00:00Z   common    10+20= 30  place-pktrm
  C2  carol 1901  Tue 11-24 18:00       2026-11-24T23:00:00Z   null      10+20= 30  place-sstat
  C3  carol 1812  Wed 11-25 07:00       2026-11-25T12:00:00Z   REJECTED TOO_FAR, no ledger rows
  C4  carol 1502  Wed 11-25 07:30       2026-11-25T12:30:00Z   uncommon  20+40= 60  place-pktrm

Edges: B2 02:50 is service day Tue, A3 03:05 is Wed (same night). A1 Sun 23:00 is the previous
week, A2 Mon 03:10 the new one. (A1 = Mon 04:00Z and B2 = 07:50Z: UTC-based math gets both wrong.)

=============================================================================================
EXPECTED VALUES at FIXED NOW (computed by hand; tests copy these literals)

/me        coins  cars_discovered  times_ridden   rank_day  rank_week  rank_all (coins metric)
  alice    250    3                4              1         2          2
  bob      250    3                4              3         1          1
  carol    120    3                3              2         3          3
  (carol with rejects counted would be 4 / 4; coins from catches x current tier would differ:
   alice 220 because 1501 is now common, carol's 1901 has a null tier.)

Leaderboard scores [time the user reached that score, UTC] -> rank
  Ordering: score desc, then earliest time reached, then user id.
  coins all : bob 250 [11-25 12:45]=1, alice 250 [11-25 13:00]=2, carol 120 [11-25 12:30]=3
              (tie: bob reached 250 first, although alice has the lower id and handle)
  coins week: bob 220=1, alice 130=2 (A2 60 + A3 40 + A4 30; not A1), carol 90=3
  coins day : alice 70=1 (A3 40 + A4 30), carol 60=2, bob 40=3 (B3 only; not B2 at 02:50)
  cars  all : bob 3 [11-25 07:50]=1, carol 3 [11-25 12:30]=2, alice 3 [11-25 13:00]=3
  cars  week: alice 3 (1501, 1704, 1201)=1, bob 2 [07:50]=2, carol 2 [12:30]=3
              (alice's 1704 counts: caught in-window, though discovered the week before)
  cars  day : alice 2 (1704, 1201)=1, carol 1 [12:30]=2, bob 1 [12:45]=3

At EARLIER NOW (Wed 02:55 local, service day Tue 11-24), window=day:
  coins: bob 180 (B1 120 + B2 60)=1, carol 30 (C2)=2, alice 0 -> absent from entries, me.rank null
  cars : bob 2=1, carol 1=2, alice 0 -> absent, me.rank null

Dex caught flags (times_ridden if caught; uncaught -> times_ridden null):
  red    order: 1501 1502 1704 1705 1812 1901
    alice: 1501(1) 1704(2)                      caught_count 2 / total 6
    bob  : none                                 caught_count 0 / total 6
    carol: 1502(1) 1705(1) 1901(1); 1812 NOT    caught_count 3 / total 6
  orange order: 1201 1202 1403 1404 1410 1411
    alice: 1201(1)                              caught_count 1 / total 6
    bob  : 1202(1) 1403(2) 1404(1)              caught_count 3 / total 6
    carol: none                                 caught_count 0 / total 6

/cars first_catch (station_id, station_name, server_ts):
  alice 1704: place-pktrm, Park Street,       2026-11-23T04:00:00Z, times_ridden 2
  alice 1501: place-dwnxg, Downtown Crossing, 2026-11-23T08:10:00Z, times_ridden 1, tier common
  bob   1403: place-state, State,             2026-11-24T17:00:00Z, times_ridden 2
  carol 1812: caught false, times_ridden null, first_catch null (rejected only)
=============================================================================================
"""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.core.types import COINS, Tier

NY = ZoneInfo("America/New_York")
SEED_NS = uuid.UUID("6f1c1b8e-4b8a-4f43-9a51-0d1d2b7c0001")
FIRST_SEEN = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)

USERS = ["alice", "bob", "carol"]

# label, line, tier, tier_provisional
CARS = [
    ("1501", "red", "common", False),
    ("1502", "red", "uncommon", False),
    ("1704", "red", "rare", True),
    ("1705", "red", "common", True),
    ("1812", "red", "epic", False),
    ("1901", "red", None, True),
    ("1201", "orange", "common", False),
    ("1202", "orange", "uncommon", True),
    ("1403", "orange", "rare", False),
    ("1404", "orange", "common", True),
    ("1410", "orange", "epic", False),
    ("1411", "orange", "legendary", True),
]

# stop_id, line, name, lat, lon (parent stations: parent_stop_id null)
STATIONS = [
    ("place-pktrm", "red", "Park Street", 42.35639, -71.0624),
    ("place-dwnxg", "red", "Downtown Crossing", 42.355518, -71.060225),
    ("place-dwnxg", "orange", "Downtown Crossing", 42.355518, -71.060225),
    ("place-sstat", "red", "South Station", 42.352271, -71.055242),
    ("place-state", "orange", "State", 42.358978, -71.057598),
]


def local(y: int, mo: int, d: int, h: int, mi: int) -> datetime:
    return datetime(y, mo, d, h, mi, tzinfo=NY).astimezone(UTC)


# tag, user, car, local server time, tier_at_catch, reason (None = accepted), station
CATCHES = [
    ("A1", "alice", "1704", local(2026, 11, 22, 23, 0), "rare", None, "place-pktrm"),
    ("A2", "alice", "1501", local(2026, 11, 23, 3, 10), "uncommon", None, "place-dwnxg"),
    ("A3", "alice", "1704", local(2026, 11, 25, 3, 5), "rare", None, "place-sstat"),
    ("A4", "alice", "1201", local(2026, 11, 25, 8, 0), "common", None, "place-state"),
    ("B0", "bob", "1404", local(2026, 11, 15, 12, 0), "common", None, "place-dwnxg"),
    ("B1", "bob", "1403", local(2026, 11, 24, 12, 0), "rare", None, "place-state"),
    ("B2", "bob", "1202", local(2026, 11, 25, 2, 50), "uncommon", None, "place-dwnxg"),
    ("B3", "bob", "1403", local(2026, 11, 25, 7, 45), "rare", None, "place-dwnxg"),
    ("C1", "carol", "1705", local(2026, 11, 16, 12, 0), "common", None, "place-pktrm"),
    ("C2", "carol", "1901", local(2026, 11, 24, 18, 0), None, None, "place-sstat"),
    ("C3", "carol", "1812", local(2026, 11, 25, 7, 0), None, "TOO_FAR", None),
    ("C4", "carol", "1502", local(2026, 11, 25, 7, 30), "uncommon", None, "place-pktrm"),
]

INSERT_CATCH = """
insert into catches (user_id, car_label, idempotency_key, lat, lon, accuracy_m, fix_ts,
                     server_ts, verdict, reason, vehicle_id, trip_id, station_id,
                     min_distance_m, tier_at_catch, is_discovery)
values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
returning id
"""

INSERT_LEDGER = """
insert into coin_ledger (user_id, catch_id, source, delta, ts) values (%s, %s, %s, %s, %s)
"""


def _base(tier: str | None) -> int:
    """B5's rule: a car with no tier yet pays Common."""
    return COINS[Tier(tier)] if tier else COINS[Tier.COMMON]


def _insert_catch(conn, *, user_id, car, server_ts, tier, reason, station, key, discovery):
    accepted = reason is None
    row = conn.execute(
        INSERT_CATCH,
        (
            user_id,
            car,
            key,
            42.3555,
            -71.0602,
            12.0,
            server_ts.replace(second=0),
            server_ts,
            "accepted" if accepted else "rejected",
            reason,
            f"R-{car}" if accepted else None,
            f"trip-{car}" if accepted else None,
            station,
            35.0 if accepted else 2100.0,
            tier if accepted else None,
            discovery,
        ),
    ).fetchone()
    catch_id = row[0]
    if accepted:
        base = _base(tier)
        conn.execute(INSERT_LEDGER, (user_id, catch_id, "catch", base, server_ts))
        if discovery:
            conn.execute(INSERT_LEDGER, (user_id, catch_id, "discovery", 2 * base, server_ts))
    return catch_id


def seed(conn) -> dict:
    """Insert the D1 fixture into empty tables. Returns {"users": {handle: id}}."""
    with conn.transaction():
        users = {}
        for handle in USERS:
            users[handle] = conn.execute(
                "insert into users (auth_sub, handle, created_at) values (%s, %s, %s) returning id",
                (f"dev:{handle}", handle, FIRST_SEEN),
            ).fetchone()[0]
        for stop_id, line, name, lat, lon in STATIONS:
            conn.execute(
                "insert into stations (stop_id, parent_stop_id, line, name, lat, lon) "
                "values (%s, null, %s, %s, %s, %s)",
                (stop_id, line, name, lat, lon),
            )
        for label, line, tier, provisional in CARS:
            conn.execute(
                "insert into cars (label, line, series, first_seen, tier, tier_provisional, "
                "tier_computed_at) values (%s, %s, %s, %s, %s, %s, %s)",
                (
                    label,
                    line,
                    label[:2],
                    FIRST_SEEN,
                    tier,
                    provisional,
                    FIRST_SEEN if tier else None,
                ),
            )
        seen: set[tuple[str, str]] = set()
        for tag, handle, car, ts, tier, reason, station in sorted(CATCHES, key=lambda c: c[3]):
            discovery = reason is None and (handle, car) not in seen
            if reason is None:
                seen.add((handle, car))
            _insert_catch(
                conn,
                user_id=users[handle],
                car=car,
                server_ts=ts,
                tier=tier,
                reason=reason,
                station=station,
                key=uuid.uuid5(SEED_NS, tag),
                discovery=discovery,
            )
    return {"users": users}


def add_filler_users(conn, n: int = 51, base_score: int = 1000) -> dict[str, int]:
    """n extra users, each with one accepted catch of 1403 worth base_score + i coins
    (all-time window only: caught Sun 11-01). Used only by the rank > 50 test."""
    ts = local(2026, 11, 1, 12, 0)
    ids = {}
    with conn.transaction():
        for i in range(n):
            handle = f"filler_{i:02d}"
            uid = conn.execute(
                "insert into users (auth_sub, handle, created_at) values (%s, %s, %s) returning id",
                (f"dev:{handle}", handle, FIRST_SEEN),
            ).fetchone()[0]
            catch_id = conn.execute(
                INSERT_CATCH,
                (
                    uid,
                    "1403",
                    uuid.uuid5(SEED_NS, handle),
                    42.3555,
                    -71.0602,
                    12.0,
                    ts,
                    ts,
                    "accepted",
                    None,
                    "R-1403",
                    "trip-1403",
                    "place-state",
                    35.0,
                    "rare",
                    True,
                ),
            ).fetchone()[0]
            conn.execute(INSERT_LEDGER, (uid, catch_id, "catch", base_score + i, ts))
            ids[handle] = uid
    return ids


def main() -> int:
    """Seed DATABASE_URL (dev DB). Refuses if any seed handle already exists."""
    import psycopg

    from app.core.config import get_settings

    url = get_settings().require("database_url")
    with psycopg.connect(url, autocommit=True) as conn:
        clash = conn.execute("select handle from users where handle = any(%s)", (USERS,)).fetchall()
        if clash:
            print(f"seed: users already exist: {[r[0] for r in clash]}", file=sys.stderr)
            return 1
        print(seed(conn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
