from __future__ import annotations

import asyncio
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app import feed
from app.feed.reader import LiveFeed
from app.feed.snapshot import Snapshot
from app.feed.stream import ObsRow, ParseStats, SSEEvent, event_rows
from app.feed.writer import write_rows

T = datetime(2026, 11, 21, 19, 0, 0, tzinfo=UTC)
SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "feed" / "sse_sample.txt"


def fixed() -> datetime:
    return T


def rows(
    vid: str, ts: datetime, labels: list[str], trip: str | None = "t1", stop: str = "70075"
) -> list[ObsRow]:
    return [
        ObsRow(
            ts=ts,
            car_label=lab,
            vehicle_id=vid,
            trip_id=trip,
            route_id="Red",
            stop_id=stop,
            current_status="STOPPED_AT",
            lat=42.35,
            lon=-71.06,
        )
        for lab in labels
    ]


def snapshot_with(vid: str, ts: datetime, labels: list[str], trip: str | None = "t1") -> Snapshot:
    snap = Snapshot(fixed)
    payload = [
        {
            "id": vid,
            "type": "vehicle",
            "attributes": {
                "carriages": [{"label": lab} for lab in labels],
                "current_status": "STOPPED_AT",
                "latitude": 42.35,
                "longitude": -71.06,
                "updated_at": ts.isoformat(),
            },
            "relationships": {
                "route": {"data": {"id": "Red", "type": "route"}},
                "trip": {"data": {"id": trip, "type": "trip"}} if trip else {"data": None},
                "stop": {"data": {"id": "70075", "type": "stop"}},
            },
        }
    ]
    event = SSEEvent(type="reset", data=json.dumps(payload))
    snap.apply(event, event_rows(event, ParseStats()))
    return snap


@pytest.fixture
def make_feed(test_db_url):
    made: list[LiveFeed] = []

    def _make(snapshot: Snapshot | None) -> LiveFeed:
        f = LiveFeed(snapshot, test_db_url, clock=fixed)
        made.append(f)
        return f

    yield _make
    for f in made:
        f.close()


def test_not_embedded_age_inf():
    f = LiveFeed(None, None, clock=fixed)
    assert f.snapshot_age_s() == math.inf
    assert f.is_replay() is False
    assert f.now() == T


@pytest.mark.asyncio
async def test_trains_with_car_finds_departed_train(conn, make_feed):
    await write_rows(conn, rows("V9", T - timedelta(minutes=2), ["x", "y"]))
    snap = snapshot_with("V1", T - timedelta(seconds=5), ["q"])  # V9 already left
    f = make_feed(snap)
    got = f.trains_with_car("x", T - timedelta(minutes=10))
    assert len(got) == 1
    assert got[0].vehicle_id == "V9"
    assert got[0].car_labels == ("x", "y")
    assert got[0].ts == T - timedelta(minutes=2)


@pytest.mark.asyncio
async def test_whole_train_same_trip_only(conn, make_feed):
    await write_rows(conn, rows("V9", T - timedelta(minutes=8), ["x", "y"], trip="t1"))
    await write_rows(conn, rows("V9", T - timedelta(minutes=5), ["x", "y"], trip="t1"))
    await write_rows(conn, rows("V9", T - timedelta(minutes=3), ["y"], trip="t2"))
    f = make_feed(None)
    got = f.trains_with_car("x", T - timedelta(minutes=10))
    assert [o.ts for o in got] == [T - timedelta(minutes=8), T - timedelta(minutes=5)]


@pytest.mark.asyncio
async def test_since_respected(conn, make_feed):
    await write_rows(conn, rows("V9", T - timedelta(minutes=15), ["x"]))
    await write_rows(conn, rows("V9", T - timedelta(minutes=5), ["x"]))
    f = make_feed(None)
    got = f.trains_with_car("x", T - timedelta(minutes=10))
    assert [o.ts for o in got] == [T - timedelta(minutes=5)]


@pytest.mark.asyncio
async def test_snapshot_and_db_not_duplicated(conn, make_feed):
    ts = T - timedelta(seconds=20)
    await write_rows(conn, rows("V9", ts, ["x", "y"]))
    f = make_feed(snapshot_with("V9", ts, ["x", "y"]))
    got = f.trains_with_car("x", T - timedelta(minutes=10))
    assert len(got) == 1
    assert got[0].car_labels == ("x", "y")


@pytest.mark.asyncio
async def test_null_trip_matches(conn, make_feed):
    await write_rows(conn, rows("V9", T - timedelta(minutes=4), ["x"], trip=None))
    f = make_feed(None)
    got = f.train_history("V9", None, T - timedelta(minutes=10))
    assert len(got) == 1
    assert got[0].trip_id is None


# --- embedded lifecycle -------------------------------------------------------------------


def sample_client_factory():
    body = SAMPLE.read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


class RecordingConnFactory:
    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        raise AssertionError("conn factory must not be called")


@pytest.mark.asyncio
async def test_embedded_start_builds_snapshot_without_writing(monkeypatch):
    monkeypatch.setenv("MBTA_API_KEY", "dummy-not-a-real-key")
    conn_factory = RecordingConnFactory()
    await feed._start(
        None,
        embedded=True,
        write=False,
        client_factory=sample_client_factory(),
        conn_factory=conn_factory,
        url="https://example.invalid/vehicles",
    )
    task = feed._task
    try:
        assert task is not None
        snap = feed.get_feed().snapshot
        found = None
        for _ in range(40):
            await asyncio.sleep(0.05)
            found = snap.vehicle_for_car("1712")
            if found is not None and found.stop_id == "70077":
                break
        assert conn_factory.calls == 0  # write=False: never opens a DB connection
        assert found is not None and found.vehicle_id == "R-5482A1B2"
        assert found.route_id == "Red"
        assert found.stop_id == "70077"  # the sample's update, not just the reset
    finally:
        await feed.stop(None)
    assert task.done()
    assert feed._task is None
    assert feed.get_feed().snapshot_age_s() == math.inf


@pytest.mark.asyncio
async def test_not_embedded_starts_nothing(monkeypatch):
    monkeypatch.setenv("MBTA_API_KEY", "dummy-not-a-real-key")
    calls: list[str] = []

    def client_factory():
        calls.append("client")
        raise AssertionError("client factory must not be called")

    async def conn_factory():
        calls.append("conn")
        raise AssertionError("conn factory must not be called")

    try:
        await feed._start(
            None,
            embedded=False,
            write=True,
            client_factory=client_factory,
            conn_factory=conn_factory,
        )
        await asyncio.sleep(0.05)
        assert feed._task is None
        assert calls == []
        assert feed.get_feed().snapshot_age_s() == math.inf
    finally:
        await feed.stop(None)
