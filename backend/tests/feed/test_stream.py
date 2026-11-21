"""A1 parser tests: SSE framing, carriage rows, backoff, and the FEED_WRITE guard."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.feed import run
from app.feed.stream import Backoff, ParseStats, SSEParser, event_rows, vehicle_rows

SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "feed" / "sse_sample.txt"


def parse_lines(lines):
    parser = SSEParser()
    events = []
    for line in lines:
        event = parser.feed(line)
        if event is not None:
            events.append(event)
    return events


def sample_events():
    return parse_lines(SAMPLE.read_text(encoding="utf-8").splitlines())


def make_vehicle(*, carriages=("1712",), route="Red", stop="70075", relationships=None):
    vehicle = {
        "id": "R-TEST",
        "type": "vehicle",
        "attributes": {
            "label": "1712-1713",
            "carriages": [{"label": c} for c in carriages],
            "updated_at": "2026-11-21T13:02:11-05:00",
            "current_status": "STOPPED_AT",
            "latitude": 42.3,
            "longitude": -71.0,
        },
        "relationships": relationships
        if relationships is not None
        else {
            "route": {"data": {"id": route, "type": "route"}},
            "trip": {"data": {"id": "T1", "type": "trip"}},
            "stop": {"data": {"id": stop, "type": "stop"}},
        },
    }
    return vehicle


def test_sample_row_counts():
    events = sample_events()
    assert [e.type for e in events] == ["reset", "update", "remove"]
    stats = ParseStats()
    rows = [event_rows(e, stats) for e in events]
    assert [len(r) for r in rows] == [12, 6, 0]

    reset_vehicles = json.loads(events[0].data)
    expected = {c["label"] for v in reset_vehicles for c in v["attributes"]["carriages"]}
    assert len(expected) == 12
    assert {r.car_label for r in rows[0]} == expected
    assert all(r.ts.tzinfo is not None for r in rows[0])
    assert rows[1][0].ts > rows[0][0].ts  # update has a later updated_at


def test_multiline_data():
    vehicle = make_vehicle(carriages=("1712", "1713"))
    # Split the JSON at two ', "' token boundaries into exactly 3 data: lines; the joining
    # newline replaces the space, which is still valid JSON whitespace.
    text = json.dumps(vehicle)
    i = text.index(', "')
    j = text.index(', "', len(text) // 2)
    parts = [text[: i + 1], text[i + 2 : j + 1], text[j + 2 :]]
    lines = ["event: update", *(f"data: {p}" for p in parts), ""]
    assert sum(1 for line in lines if line.startswith("data:")) == 3

    (event,) = parse_lines(lines)
    assert json.loads(event.data)["id"] == "R-TEST"
    stats = ParseStats()
    rows = event_rows(event, stats)
    assert [r.car_label for r in rows] == ["1712", "1713"]
    assert stats.malformed_events == 0


def test_null_and_absent_stop():
    null_stop = make_vehicle(
        relationships={
            "route": {"data": {"id": "Red"}},
            "stop": {"data": None},
            "trip": {"data": None},
        }
    )
    absent_stop = make_vehicle(relationships={"route": {"data": {"id": "Red"}}})
    stats = ParseStats()
    rows = vehicle_rows(null_stop, stats) + vehicle_rows(absent_stop, stats)
    assert len(rows) == 2
    assert all(r.stop_id is None for r in rows)
    assert all(r.trip_id is None for r in rows)
    assert all(r.route_id == "Red" for r in rows)
    assert stats.malformed_vehicles == 0


def test_empty_carriages_skipped_and_counted():
    stats = ParseStats()
    rows = vehicle_rows(make_vehicle(carriages=(), route="Blue"), stats)
    assert rows == []
    assert stats.skipped_empty_carriages["Blue"] == 1


def test_label_kept_verbatim():
    stats = ParseStats()
    (row,) = vehicle_rows(make_vehicle(carriages=("0712",)), stats)
    assert row.car_label == "0712"


def test_backoff():
    b = Backoff()
    assert [b.next() for _ in range(8)] == [1, 2, 4, 8, 16, 32, 60, 60]
    b.reset()
    assert b.next() == 1


def test_refuses_without_feed_write(monkeypatch, capsys):
    monkeypatch.delenv("FEED_WRITE", raising=False)
    monkeypatch.setenv("MBTA_API_KEY", "dummy-not-a-key")  # so only the guard can stop main()
    calls = []

    def client_factory():
        calls.append("client")
        raise AssertionError("client factory must not be called")

    def conn_factory():
        calls.append("conn")
        raise AssertionError("conn factory must not be called")

    with pytest.raises(SystemExit) as exc:
        run.main(client_factory=client_factory, conn_factory=conn_factory)
    assert exc.value.code == 2
    assert calls == []
    assert "FEED_WRITE=1 is required" in capsys.readouterr().err
