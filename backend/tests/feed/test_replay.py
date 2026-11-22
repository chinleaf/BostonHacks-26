"""A7: the time-shifted demo replay (ReplayFeed) and its refusals.

now() is real time; recorded observations are shifted by offset = wall at start - REPLAY_AT.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import feed
from app.core import db as core_db
from app.feed.backfill_cars import backfill
from app.feed.fixture import FixtureFeed, ReplayFeed, import_rows, read_file
from app.main import app
from app.rarity.job import run_job

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "feed"
REAL = FIXTURES / "obs_20261121_21.jsonl.gz"
SCENARIOS = FIXTURES / "SCENARIOS.md"
START = datetime(2026, 11, 21, 21, 2, 0, tzinfo=UTC)
END = datetime(2026, 11, 21, 21, 42, 0, tzinfo=UTC)
W0 = datetime(2026, 11, 22, 1, 0, 0, tzinfo=UTC)  # a "real" wall instant, hours after the recording
REPLAY_ENV = {
    "FEED_MODE": "replay",
    "REPLAY_FIXTURE": "tests/fixtures/feed/obs_20261121_21.jsonl.gz",
    "REPLAY_AT": "2026-11-21T21:14:00Z",
    "FEED_EMBEDDED": "0",
    "FEED_WRITE": "0",
}


class Wall:
    def __init__(self, t: datetime) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


def fact(fact_id: str) -> dict:
    text = SCENARIOS.read_text(encoding="utf-8")
    facts = json.loads(re.search(r"```json\s*\n(.*?)\n```", text, re.DOTALL).group(1))
    f = next(f for f in facts if f["id"] == fact_id)
    f["_ts"] = datetime.fromisoformat(f["ts"]).astimezone(UTC)
    return f


# --- refusals --------------------------------------------------------------------------------


def set_env(monkeypatch, **extra) -> None:
    for k, v in {**REPLAY_ENV, **extra}.items():
        monkeypatch.setenv(k, v)


@pytest.mark.asyncio
async def test_replay_refuses_production_db(monkeypatch):
    set_env(monkeypatch, DATABASE_URL="postgresql://nobody@127.0.0.1:1/tdex")
    try:
        with pytest.raises(RuntimeError, match=r"'tdex'.*_replay"):
            await feed.start(None)
        assert not isinstance(feed.get_feed(), ReplayFeed)
    finally:
        await feed.stop(None)


@pytest.mark.asyncio
async def test_replay_refuses_writer_and_embedded(monkeypatch):
    replay_url = "postgresql://nobody@127.0.0.1:1/tdex_replay"
    try:
        for flag in ("FEED_WRITE", "FEED_EMBEDDED"):
            set_env(monkeypatch, DATABASE_URL=replay_url, **{flag: "1"})
            with pytest.raises(RuntimeError, match="FEED_EMBEDDED=1 / FEED_WRITE=1"):
                await feed.start(None)
            assert not isinstance(feed.get_feed(), ReplayFeed)
            monkeypatch.setenv(flag, "0")
    finally:
        await feed.stop(None)


# --- ReplayFeed (pure) -----------------------------------------------------------------------


def test_clock_is_real_and_replay_advances():
    f = fact("orange-1406-masta")
    replay_at = f["_ts"] - timedelta(seconds=60)
    wall = Wall(W0)
    rf = ReplayFeed(REAL, replay_at, wall=wall)
    offset = W0 - replay_at
    assert rf.offset == offset
    assert rf.now() == W0
    shifted = f["_ts"] + offset

    before = rf.trains_with_car("1406", W0 - timedelta(minutes=10))
    assert before, "1406's train was seen before REPLAY_AT"
    assert all(o.ts != shifted for o in before)  # 60 s in the future (fixture time)
    assert all(o.ts <= rf.now() for o in before)

    wall.t = W0 + timedelta(seconds=90)
    after = rf.trains_with_car("1406", wall.t - timedelta(minutes=10))
    hit = [o for o in after if o.ts == shifted and o.stop_id == f["stop_id"]]
    assert len(hit) == 1
    assert (hit[0].lat, hit[0].lon, hit[0].current_status) == (f["lat"], f["lon"], "STOPPED_AT")
    assert all(o.ts <= rf.now() for o in after)


def test_replay_at_outside_window_rejected():
    for bad in (START - timedelta(seconds=1), END, END + timedelta(minutes=5)):
        with pytest.raises(ValueError, match="outside the fixture window"):
            ReplayFeed(REAL, bad, wall=Wall(W0))
    ReplayFeed(REAL, START, wall=Wall(W0))  # the start itself is playable


def test_snapshot_age_after_recording_ends():
    wall = Wall(W0)
    rf = ReplayFeed(REAL, START, wall=wall)
    assert rf.snapshot_age_s() == 0.0
    wall.t = W0 + (END - START) - timedelta(seconds=1)
    assert rf.snapshot_age_s() == 0.0
    wall.t = W0 + (END - START) + timedelta(seconds=61)
    assert rf.snapshot_age_s() > 60
    assert rf.playable == END - START


def test_fixturefeed_unchanged():
    at = datetime(2026, 11, 21, 21, 20, tzinfo=UTC)
    ff = FixtureFeed(REAL, at)
    first = ff.now()
    time.sleep(0.01)
    assert first == at and ff.now() == at  # B6a relies on this staying frozen
    assert ff.snapshot_age_s() == 0.0 and ff.is_replay() is True


# --- end to end through the real app ----------------------------------------------------------


def _loop_factory():
    return asyncio.SelectorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()


@pytest.fixture
def replay_db(test_db_url, monkeypatch):
    """tdex_test holding the fixture (unshifted) + cars + tiers, like prepare-replay does."""
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("FEED_EMBEDDED", "0")
    monkeypatch.setenv("FEED_MODE", "live")  # the lifespan must not try replay against _test
    with psycopg.connect(test_db_url, autocommit=True) as c:
        c.execute("truncate car_observations, cars")
    import_rows(REAL, test_db_url)
    with psycopg.connect(test_db_url) as c:
        backfill(c)
        run_job(c, END)
    yield test_db_url


@pytest.fixture
def client(replay_db):
    with TestClient(app, backend_options={"loop_factory": _loop_factory}) as c:
        yield c
    assert core_db._pool is None, "the app's DB pool outlived its event loop"


def test_replay_catch_accepted_end_to_end(monkeypatch, client, replay_db):
    f = fact("orange-1406-masta")
    # recorded_now() = fact ts + 30 s, at a fixed "real" wall W0
    rf = ReplayFeed(REAL, f["_ts"] + timedelta(seconds=30), wall=Wall(W0))
    monkeypatch.setattr(feed, "_feed", rf)
    monkeypatch.setenv("DEV_AUTH", "1")
    monkeypatch.setenv("JWT_SECRET", "test-secret-for-a7-replay-tests-0123456789")
    handle = f"a7_{uuid.uuid4().hex[:8]}"
    user_id = None
    try:
        r = client.post("/auth/dev", json={"handle": handle})
        assert r.status_code == 200, r.text
        tok = r.json()
        user_id = tok["user_id"]
        body = {
            "car_label": "1406",
            "lat": f["lat"],
            "lon": f["lon"],
            "accuracy_m": 10,
            "fix_ts": W0.strftime("%Y-%m-%dT%H:%M:%SZ"),  # real-time fix, like the phone
            "idempotency_key": str(uuid.uuid4()),
            "is_simulated": False,
        }
        r = client.post("/catch", json=body, headers={"Authorization": f"Bearer {tok['token']}"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["verdict"] == "accepted", out
        assert out["replay"] is True
        assert out["station_id"] == f["parent_station_id"]
        assert out["tier"] is not None
    finally:
        if user_id is not None:
            with psycopg.connect(replay_db, autocommit=True) as c:
                c.execute("delete from coin_ledger where user_id = %s", (user_id,))
                c.execute("delete from catches where user_id = %s", (user_id,))
                c.execute("delete from users where id = %s", (user_id,))


def test_health_in_replay_counts_recorded_window(monkeypatch, client, replay_db):
    f = fact("orange-1406-masta")
    rf = ReplayFeed(REAL, f["_ts"] + timedelta(seconds=30), wall=Wall(W0))
    monkeypatch.setattr(feed, "_feed", rf)
    body = client.get("/health").json()
    rec = rf.recorded_now()
    with psycopg.connect(replay_db) as c:
        (expected,) = c.execute(
            "select count(*) from car_observations where ts > %s and ts <= %s",
            (rec - timedelta(minutes=5), rec),
        ).fetchone()
    assert body["replay"] is True
    assert body["snapshot_age_s"] == 0.0
    assert expected > 0
    assert body["observations_last_5m"] == expected
    assert body["cars_in_snapshot"] > 0
    assert body["last_event_at"] is not None


def test_fixture_window_constants_match_file():
    header, _ = read_file(REAL)
    assert datetime.fromisoformat(header["start"]) == START
    assert datetime.fromisoformat(header["end"]) == END
