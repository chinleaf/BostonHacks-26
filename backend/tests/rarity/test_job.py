from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.core.servicetime import service_date
from app.core.types import Tier
from app.rarity.job import run_job, tier_for

M = timedelta(minutes=1)
DAY1 = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)  # service date 2026-11-20
DAY2 = datetime(2026, 11, 21, 15, 0, tzinfo=UTC)  # service date 2026-11-21
NOW = datetime(2026, 11, 23, 0, 0, tzinfo=UTC)

L, E, R, U, C = Tier.LEGENDARY, Tier.EPIC, Tier.RARE, Tier.UNCOMMON, Tier.COMMON
PART6 = {  # n -> (L, E, R, U, C), the Part 6 table
    99: (1, 3, 15, 30, 50),
    78: (1, 2, 12, 24, 39),
    54: (1, 1, 8, 17, 27),
    42: (1, 1, 6, 13, 21),
    2: (1, 0, 0, 0, 1),
}


def counts(n: int) -> tuple[int, ...]:
    c = Counter(tier_for(r, n) for r in range(1, n + 1))
    return tuple(c[t] for t in (L, E, R, U, C))


async def add_car(conn, label: str, line: str = "red") -> None:
    await conn.execute(
        "insert into cars (label, line, series, first_seen) values (%s, %s, %s, %s)",
        (label, line, label[:2], DAY1),
    )


async def add_minutes(conn, label: str, start: datetime, n: int, route: str = "Red") -> None:
    """One row per minute for n distinct minutes from start."""
    for i in range(n):
        await conn.execute(
            "insert into car_observations (ts, car_label, vehicle_id, route_id) "
            "values (%s, %s, 'V1', %s)",
            (start + i * M, label, route),
        )


def job(test_db_url, now: datetime = NOW):
    with psycopg.connect(test_db_url) as c:
        return run_job(c, now)


async def tiers(conn) -> dict[str, str]:
    cur = await conn.execute("select label, tier from cars")
    return dict(await cur.fetchall())


# --- pure ----------------------------------------------------------------------------------


def test_tier_for_100_cars():
    assert counts(100) == (1, 4, 15, 30, 50)
    for n, expected in PART6.items():
        assert counts(n) == expected, n


# --- DB ------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_one_day_car_rarer_than_two_day_car(conn, test_db_url):
    assert service_date(DAY1) != service_date(DAY2)
    for label in ("9001", "1001", "1002"):  # A sorts last, so a tie would not save it
        await add_car(conn, label)
    await add_minutes(conn, "9001", DAY1, 30)  # A: day 1 only
    for label in ("1001", "1002"):  # B, C: both days
        await add_minutes(conn, label, DAY1, 30)
        await add_minutes(conn, label, DAY2, 30)
    result = job(test_db_url)
    assert result.D == 2
    t = await tiers(conn)
    assert t["9001"] == "legendary"
    assert t["1001"] != "legendary" and t["1002"] != "legendary"
    assert result.minutes["9001"] < result.minutes["1001"]


@pytest.mark.asyncio
async def test_minutes_are_distinct_minutes(conn, test_db_url):
    await add_car(conn, "2000")
    await add_car(conn, "1000")
    for s in range(0, 60, 10):  # 6 rows in one minute
        await conn.execute(
            "insert into car_observations (ts, car_label, vehicle_id, route_id) "
            "values (%s, '2000', 'V1', 'Red')",
            (DAY1 + timedelta(seconds=s),),
        )
    await add_minutes(conn, "1000", DAY1, 2)  # 2 rows in 2 minutes
    result = job(test_db_url)
    assert result.minutes == {"2000": 1, "1000": 2}
    t = await tiers(conn)
    assert t["2000"] == "legendary" and t["1000"] == "common"


@pytest.mark.asyncio
async def test_service_day_boundary(conn, test_db_url):
    # 2026-11-21 is EST (UTC-5): 02:59 local = 07:59Z, 03:01 local = 08:01Z, same UTC date.
    before = datetime(2026, 11, 21, 7, 59, tzinfo=UTC)
    after = datetime(2026, 11, 21, 8, 1, tzinfo=UTC)
    assert before.date() == after.date()
    assert service_date(before) != service_date(after)
    await add_car(conn, "1520")
    await add_minutes(conn, "1520", before, 1)
    await add_minutes(conn, "1520", after, 1)
    assert job(test_db_url).D == 2


@pytest.mark.asyncio
async def test_tier_counts_100_synthetic_cars(conn, test_db_url):
    await conn.execute(
        "insert into cars (label, line, series, first_seen) "
        "select (2000 + i)::text, 'red', '20', %s from generate_series(1, 100) i",
        (DAY1,),
    )
    await conn.execute(
        "insert into car_observations (ts, car_label, vehicle_id, route_id) "
        "select %s + make_interval(mins => m), (2000 + i)::text, 'V1', 'Red' "
        "from generate_series(1, 100) i, generate_series(0, i - 1) m",
        (DAY1,),
    )
    for label in ("0703", "0702"):  # tie on another line: the lower label is rarer
        await add_car(conn, label, "blue")
        await add_minutes(conn, label, DAY1, 5, route="Blue")
    result = job(test_db_url)
    assert result.minutes["2001"] == 1 and result.minutes["2100"] == 100
    c = result.per_line["red"]
    assert tuple(c[t] for t in (L, E, R, U, C)) == (1, 4, 15, 30, 50)
    t = await tiers(conn)
    assert t["2001"] == "legendary"
    assert t["2100"] == "common"
    assert t["0702"] == "legendary" and t["0703"] == "common"


@pytest.mark.asyncio
async def test_provisional_flag(conn, test_db_url):
    await add_car(conn, "1520")
    for d in range(6):
        await add_minutes(conn, "1520", DAY1 + timedelta(days=d), 1)
    later = DAY1 + timedelta(days=10)  # after every row
    r6 = job(test_db_url, later)
    assert r6.D == 6 and r6.provisional is True
    cur = await conn.execute("select bool_and(tier_provisional) from cars")
    assert (await cur.fetchone())[0] is True
    await add_minutes(conn, "1520", DAY1 + timedelta(days=6), 1)
    r7 = job(test_db_url, later)
    assert r7.D == 7 and r7.provisional is False
    cur = await conn.execute("select bool_or(tier_provisional) from cars")
    assert (await cur.fetchone())[0] is False


@pytest.mark.asyncio
async def test_job_never_touches_catches_or_ledger(conn, test_db_url):
    tag = uuid.uuid4().hex[:12]
    await add_car(conn, "1406", "orange")
    await add_minutes(conn, "1406", DAY1, 3, route="Orange")
    cur = await conn.execute(
        "insert into users (auth_sub, handle) values (%s, %s) returning id",
        (f"dev:a5-{tag}", f"a5-{tag}"),
    )
    user_id = (await cur.fetchone())[0]
    catch_id = None
    try:
        cur = await conn.execute(
            "insert into catches (user_id, car_label, idempotency_key, lat, lon, accuracy_m, "
            "fix_ts, server_ts, verdict, tier_at_catch) values "
            "(%s, '1406', %s, 42.34, -71.08, 10, %s, %s, 'accepted', 'common') returning id",
            (user_id, uuid.uuid4(), DAY1, DAY1),
        )
        catch_id = (await cur.fetchone())[0]
        cur = await conn.execute(
            "insert into coin_ledger (user_id, catch_id, source, delta, ts) "
            "values (%s, %s, 'catch', 10, %s) returning id",
            (user_id, catch_id, DAY1),
        )
        ledger_id = (await cur.fetchone())[0]

        async def snap():
            c1 = await conn.execute("select * from catches where id = %s", (catch_id,))
            c2 = await conn.execute("select * from coin_ledger where id = %s", (ledger_id,))
            return await c1.fetchone(), await c2.fetchone()

        before = await snap()
        job(test_db_url)
        assert (await tiers(conn))["1406"] == "legendary"  # cars did change
        assert await snap() == before
    finally:
        if catch_id is not None:
            await conn.execute("delete from coin_ledger where catch_id = %s", (catch_id,))
            await conn.execute("delete from catches where id = %s", (catch_id,))
        await conn.execute("delete from users where id = %s", (user_id,))


@pytest.mark.asyncio
async def test_job_uses_passed_now(conn, test_db_url):
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    await add_car(conn, "1001")  # seen before now
    await add_car(conn, "9009")  # seen only after now
    await add_minutes(conn, "1001", now - timedelta(days=1), 5)
    await add_minutes(conn, "9009", now + timedelta(days=1), 10)
    result = job(test_db_url, now)
    assert result.D == 1
    assert result.minutes == {"1001": 5, "9009": 0}
    assert (await tiers(conn))["9009"] == "legendary"
    cur = await conn.execute("select distinct tier_computed_at from cars")
    assert await cur.fetchall() == [(now,)]
