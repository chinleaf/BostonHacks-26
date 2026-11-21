from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.feed import run
from app.feed.stream import (
    Backoff,
    ParseStats,
    SSEEvent,
    SSEParser,
    event_rows,
    vehicle_rows,
)

SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "feed" / "sse_sample.txt"


def parse_lines(lines: list[str]) -> list[SSEEvent]:
    parser = SSEParser()
    events = []
    for line in lines:
        event = parser.feed(line)
        if event is not None:
            events.append(event)
    return events


def vehicle(
    vid: str = "B-1",
    route: str | None = "Blue",
    labels: list[str] | None = None,
    stop: object = "absent",
    updated_at: str = "2026-11-21T14:00:00-05:00",
) -> dict:
    labels = ["0712"] if labels is None else labels
    rels: dict = {"route": {"data": {"id": route, "type": "route"}}}
    if stop != "absent":
        rels["stop"] = {"data": stop}
    return {
        "id": vid,
        "type": "vehicle",
        "attributes": {
            "label": "0712-0713",
            "carriages": [{"label": lbl} for lbl in labels],
            "current_status": "STOPPED_AT",
            "latitude": 42.36,
            "longitude": -71.06,
            "updated_at": updated_at,
        },
        "relationships": rels,
    }


def test_sample_row_counts():
    events = parse_lines(SAMPLE.read_text(encoding="utf-8").splitlines())
    assert [e.type for e in events] == ["reset", "update", "remove"]
    stats = ParseStats()
    per_event = [event_rows(e, stats) for e in events]
    assert [len(r) for r in per_event] == [12, 6, 0]
    assert sorted(r.car_label for r in per_event[0]) == sorted(
        [
            "1712",
            "1713",
            "1820",
            "1821",
            "1906",
            "1907",
            "1400",
            "1401",
            "1430",
            "1431",
            "1462",
            "1463",
        ]
    )
    assert {r.route_id for r in per_event[0]} == {"Red", "Orange"}


def test_multiline_data():
    body = json.dumps(vehicle(vid="R-9", route="Red", labels=["1500", "1501"]))
    a, b = body.index('"attributes"'), body.index('"relationships"')
    lines = [
        "event: update",
        "data: " + body[:a],
        "data: " + body[a:b],
        "data:" + body[b:],
        "",
    ]
    (event,) = parse_lines(lines)
    rows = event_rows(event, ParseStats())
    assert [r.car_label for r in rows] == ["1500", "1501"]
    assert rows[0].vehicle_id == "R-9"


def test_null_and_absent_stop():
    stats = ParseStats()
    null_stop = vehicle(vid="G-1", route="Green-B", labels=["3801"], stop=None)
    no_stop = vehicle(vid="G-2", route="Green-C", labels=["3802"])
    rows = vehicle_rows(null_stop, stats) + vehicle_rows(no_stop, stats)
    assert len(rows) == 2
    assert all(r.stop_id is None for r in rows)
    assert stats.malformed_vehicles == 0


def test_empty_carriages_skipped_and_counted():
    stats = ParseStats()
    assert vehicle_rows(vehicle(route="Blue", labels=[]), stats) == []
    assert stats.skipped_empty_carriages["Blue"] == 1


def test_label_kept_verbatim():
    (row,) = vehicle_rows(vehicle(labels=["0712"]), ParseStats())
    assert row.car_label == "0712"


def test_backoff():
    b = Backoff()
    assert [b.next() for _ in range(8)] == [1, 2, 4, 8, 16, 32, 60, 60]
    b.reset()
    assert b.next() == 1


@pytest.mark.asyncio
async def test_refuses_without_feed_write(monkeypatch):
    monkeypatch.delenv("FEED_WRITE", raising=False)
    # Everything else is present, so only the FEED_WRITE guard can stop startup.
    monkeypatch.setenv("MBTA_API_KEY", "dummy-not-a-real-key")
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/never_test")
    calls: list[str] = []

    def client_factory():
        calls.append("client")
        raise AssertionError("client factory must not be called")

    async def conn_factory():
        calls.append("conn")
        raise AssertionError("conn factory must not be called")

    with pytest.raises(SystemExit) as exc:
        await run.main(client_factory=client_factory, conn_factory=conn_factory)
    assert exc.value.code == 2
    assert calls == []
