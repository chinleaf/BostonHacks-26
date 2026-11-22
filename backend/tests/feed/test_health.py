"""GET /health against any FeedReader, with observations counted from the test DB."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import feed
from app.core import db as core_db
from app.feed.reader import LiveFeed
from app.feed.snapshot import Snapshot
from app.feed.stream import ParseStats, SSEParser, event_rows
from app.main import app

REPO = Path(__file__).resolve().parents[3]
HEALTH_EXAMPLE = REPO / "contract" / "examples" / "health.json"
SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "feed" / "sse_sample.txt"
T = datetime(2026, 11, 21, 19, 0, 0, 750000, tzinfo=UTC)  # fraction must be truncated


class Clock:
    def __init__(self, t: datetime) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


class ProtocolOnlyFeed:
    """Exactly the 5 FeedReader methods."""

    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self):
        return self._now

    def snapshot_age_s(self):
        return 0.0

    def is_replay(self):
        return True

    def trains_with_car(self, car_label, since):
        return []

    def train_history(self, vehicle_id, trip_id, since):
        return []


def live_feed_with_reset(clock: Clock) -> LiveFeed:
    """A LiveFeed whose snapshot got the sample's reset (2 vehicles x 6 carriages) at clock()."""
    snap = Snapshot(clock)
    parser = SSEParser()
    for line in SAMPLE.read_text(encoding="utf-8").splitlines():
        event = parser.feed(line)
        if event is not None and event.type == "reset":
            snap.apply(event, event_rows(event, ParseStats()))
            break
    return LiveFeed(snap, None, clock=clock)


def _loop_factory():
    return asyncio.SelectorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()


@pytest.fixture
def db_url(test_db_url, monkeypatch):
    """App pool -> the test DB; car_observations truncated; never a real stream."""
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("FEED_EMBEDDED", "0")
    with psycopg.connect(test_db_url, autocommit=True) as c:
        c.execute("truncate car_observations")
    yield test_db_url


@pytest.fixture
def client(db_url):
    with TestClient(app, backend_options={"loop_factory": _loop_factory}) as c:
        yield c
    # The app lifespan (main.py) runs core.db.close() at shutdown; no pool may outlive the loop.
    assert core_db._pool is None, "the app's DB pool outlived its event loop"


def insert_obs(url: str, label: str, ts: datetime) -> None:
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(
            "insert into car_observations (ts, car_label, vehicle_id, route_id) "
            "values (%s, %s, 'V1', 'Red')",
            (ts, label),
        )


def strict_json(text: str):
    def _raise(name):
        raise ValueError(f"non-JSON constant {name} in /health body")

    return json.loads(text, parse_constant=_raise)


# --- tests ----------------------------------------------------------------------------------


def test_stale_after_70s_without_events(monkeypatch, client):
    clock = Clock(T)
    monkeypatch.setattr(feed, "_feed", live_feed_with_reset(clock))
    clock.t = T + timedelta(seconds=70)
    r = client.get("/health")
    assert r.status_code == 200
    body = strict_json(r.text)
    assert body["snapshot_age_s"] > 60
    assert body["snapshot_age_s"] == 70.0
    assert body["cars_in_snapshot"] == 12
    assert body["last_event_at"] == "2026-11-21T19:00:00Z"


def test_observations_counted_from_db_not_memory(monkeypatch, client, db_url):
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(feed, "_feed", live_feed_with_reset(Clock(now)))
    m = timedelta(minutes=1)
    for i, ts in enumerate([now - 4 * m, now - m, now]):  # in (now-5m, now]
        insert_obs(db_url, f"in{i}", ts)
    insert_obs(db_url, "old0", now - 5 * m - timedelta(seconds=1))
    insert_obs(db_url, "old1", now - 10 * m)
    insert_obs(db_url, "future", now + timedelta(seconds=1))
    body = strict_json(client.get("/health").text)
    assert body["cars_in_snapshot"] == 12
    assert body["observations_last_5m"] == 3  # not 12 (memory), not 6 (all rows)


def test_protocol_only_feed(monkeypatch, client):
    monkeypatch.setattr(feed, "_feed", ProtocolOnlyFeed(T))
    r = client.get("/health")
    assert r.status_code == 200
    body = strict_json(r.text)
    assert body["cars_in_snapshot"] == 0
    assert body["last_event_at"] is None
    assert body["replay"] is True
    assert body["snapshot_age_s"] == 0.0


def test_no_feed_reports_finite_age(monkeypatch, client):
    monkeypatch.setattr(feed, "_feed", LiveFeed(snapshot=None, conninfo=None))
    r = client.get("/health")
    assert r.status_code == 200
    body = strict_json(r.text)
    assert body["snapshot_age_s"] == 86400.0
    assert body["cars_in_snapshot"] == 0 and body["last_event_at"] is None


def test_shape_matches_contract(monkeypatch, client):
    example = json.loads(HEALTH_EXAMPLE.read_text(encoding="utf-8"))
    for fake in (live_feed_with_reset(Clock(T)), ProtocolOnlyFeed(T)):
        monkeypatch.setattr(feed, "_feed", fake)
        body = strict_json(client.get("/health").text)
        assert list(body) == list(example)  # same keys, same order, nothing extra
        assert type(body["snapshot_age_s"]) is float
        assert type(body["cars_in_snapshot"]) is int
        assert type(body["observations_last_5m"]) is int
        assert type(body["replay"]) is bool
        assert body["last_event_at"] is None or type(body["last_event_at"]) is str
