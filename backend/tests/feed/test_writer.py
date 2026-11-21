"""A1 writer tests against the real test DB (TEST_DATABASE_URL, name must end in _test)."""

from __future__ import annotations

import pytest

from app.feed.stream import ParseStats, event_rows, vehicle_rows
from app.feed.writer import write_rows
from tests.feed.test_stream import make_vehicle, sample_events


async def count(conn, where: str = "true") -> int:
    cur = await conn.execute(f"select count(*) from car_observations where {where}")
    return (await cur.fetchone())[0]


@pytest.mark.asyncio
async def test_same_update_twice_no_duplicates(db_conn):
    update = next(e for e in sample_events() if e.type == "update")
    rows = event_rows(update, ParseStats())
    assert len(rows) == 6

    assert await write_rows(db_conn, rows) == 6
    assert await write_rows(db_conn, rows) == 0
    assert await count(db_conn) == 6


@pytest.mark.asyncio
async def test_null_stop_written(db_conn):
    null_stop = make_vehicle(
        relationships={
            "route": {"data": {"id": "Red"}},
            "stop": {"data": None},
            "trip": {"data": None},
        }
    )
    absent_stop = make_vehicle(
        carriages=("1713",), relationships={"route": {"data": {"id": "Red"}}}
    )
    stats = ParseStats()
    rows = vehicle_rows(null_stop, stats) + vehicle_rows(absent_stop, stats)

    assert await write_rows(db_conn, rows) == 2
    assert await count(db_conn, "stop_id is null") == 2
    assert await count(db_conn, "route_id = 'Red' and lat is not null") == 2
