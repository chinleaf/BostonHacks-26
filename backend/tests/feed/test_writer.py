from __future__ import annotations

from pathlib import Path

import pytest

from app.feed.stream import ParseStats, SSEParser, event_rows, vehicle_rows
from app.feed.writer import write_rows
from tests.feed.test_stream import vehicle

SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "feed" / "sse_sample.txt"


def sample_update_rows():
    parser = SSEParser()
    for line in SAMPLE.read_text(encoding="utf-8").splitlines():
        event = parser.feed(line)
        if event is not None and event.type == "update":
            return event_rows(event, ParseStats())
    raise AssertionError("sample has no update event")


async def count(conn, where: str = "true") -> int:
    cur = await conn.execute(f"select count(*) from car_observations where {where}")
    return (await cur.fetchone())[0]


@pytest.mark.asyncio
async def test_same_update_twice_no_duplicates(conn):
    rows = sample_update_rows()
    assert len(rows) == 6
    assert await write_rows(conn, rows) == 6
    assert await write_rows(conn, rows) == 0
    assert await count(conn) == 6


@pytest.mark.asyncio
async def test_null_stop_written(conn):
    stats = ParseStats()
    rows = vehicle_rows(
        vehicle(vid="G-1", route="Green-B", labels=["3801"], stop=None), stats
    ) + vehicle_rows(vehicle(vid="G-2", route="Green-C", labels=["3802"]), stats)
    assert await write_rows(conn, rows) == 2
    assert await count(conn, "stop_id is null") == 2
