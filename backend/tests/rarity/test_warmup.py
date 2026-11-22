"""A8: late-joining cars rank Common and never shift anyone else's rank."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.types import Tier
from app.rarity.job import compute, late_joiners
from tests.rarity.test_job import DAY1, L, add_car, add_minutes, job, tiers

H = timedelta(hours=1)
LATE = DAY1 + 2 * H  # 2 h after log_start (DAY1): a late joiner while now is within 24 h
NOW_SOON = DAY1 + 3 * H


async def add_late_car(conn, label: str, first_seen, line: str = "red", route: str = "Red"):
    await conn.execute(
        "insert into cars (label, line, series, first_seen) values (%s, %s, %s, %s)",
        (label, line, label[:2], first_seen),
    )
    await add_minutes(conn, label, first_seen, 1, route=route)


async def seed_red(conn, n: int = 20) -> list[str]:
    labels = [str(2000 + i) for i in range(1, n + 1)]
    for i, label in enumerate(labels):
        await add_car(conn, label)
        await add_minutes(conn, label, DAY1, 10 + i)
    return labels


def test_late_joiners_pure():
    cars = [("1", "red", DAY1), ("2", "red", DAY1 + H), ("3", "red", DAY1 + H + timedelta(seconds=1))]
    assert late_joiners(cars, DAY1, DAY1 + 3 * H) == {"3"}
    assert late_joiners(cars, DAY1, DAY1 + 25 * H + H) == set()


@pytest.mark.asyncio
async def test_late_joiner_is_not_legendary(conn, test_db_url):
    others = await seed_red(conn)
    await add_late_car(conn, "9100", LATE)
    result = job(test_db_url, NOW_SOON)
    t = await tiers(conn)
    assert t["9100"] == "common"
    baseline = compute([(lb, "red") for lb in others], result.minutes, result.D)
    assert {lb: Tier(t[lb]) for lb in others} == baseline.tiers
    assert sum(1 for v in t.values() if v == "legendary") == 1


@pytest.mark.asyncio
async def test_late_joiner_ranks_normally_after_24h(conn, test_db_url):
    await seed_red(conn)
    await add_late_car(conn, "9100", LATE)
    job(test_db_url, LATE + 25 * H)
    assert (await tiers(conn))["9100"] == "legendary"


@pytest.mark.asyncio
async def test_start_cars_never_late(conn, test_db_url):
    await seed_red(conn)
    await conn.execute(
        "insert into cars (label, line, series, first_seen) values ('9200', 'red', '92', %s)",
        (DAY1 + timedelta(minutes=30),),
    )
    await add_minutes(conn, "9200", DAY1 + timedelta(minutes=30), 1)
    job(test_db_url, NOW_SOON)
    assert (await tiers(conn))["9200"] == "legendary"


@pytest.mark.asyncio
async def test_warmup_does_not_shift_ranks(conn, test_db_url):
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
    for i in range(5):
        await add_late_car(conn, f"91{i:02d}", LATE)
    result = job(test_db_url, NOW_SOON)
    t = await tiers(conn)
    hundred = [t[str(2000 + i)] for i in range(1, 101)]
    got = tuple(hundred.count(x.value) for x in (L, Tier.EPIC, Tier.RARE, Tier.UNCOMMON, Tier.COMMON))
    assert got == (1, 4, 15, 30, 50)
    assert all(t[f"91{i:02d}"] == "common" for i in range(5))
    assert sum(result.per_line["red"].values()) == 105


@pytest.mark.asyncio
async def test_line_with_only_warmup_cars(conn, test_db_url):
    await seed_red(conn)
    await add_late_car(conn, "3901", LATE, line="green", route="Green-B")
    await add_late_car(conn, "3902", LATE, line="green", route="Green-B")
    result = job(test_db_url, NOW_SOON)
    t = await tiers(conn)
    assert t["3901"] == t["3902"] == "common"
    assert result.per_line["green"][Tier.COMMON] == 2
