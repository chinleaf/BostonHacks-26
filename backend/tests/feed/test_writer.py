from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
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
async def test_writer_inserts_common(conn):
    rows = sample_update_rows()
    await write_rows(conn, rows)
    cur = await conn.execute("select count(*), count(*) filter (where tier = 'common' "
                             "and tier_provisional) from cars")
    total, born_common = await cur.fetchone()
    assert total > 0 and born_common == total
    label = rows[0].car_label
    await conn.execute("update cars set tier = 'epic', tier_provisional = false where label = %s",
                       (label,))
    later = [replace(rows[0], ts=rows[0].ts + timedelta(minutes=5))]
    await write_rows(conn, later)
    cur = await conn.execute("select tier, tier_provisional from cars where label = %s", (label,))
    assert await cur.fetchone() == ("epic", False)


@pytest.mark.asyncio
async def test_null_stop_written(conn):
    stats = ParseStats()
    rows = vehicle_rows(
        vehicle(vid="G-1", route="Green-B", labels=["3801"], stop=None), stats
    ) + vehicle_rows(vehicle(vid="G-2", route="Green-C", labels=["3802"]), stats)
    assert await write_rows(conn, rows) == 2
    assert await count(conn, "stop_id is null") == 2
