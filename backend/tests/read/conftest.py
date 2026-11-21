"""Fixtures for D's read tests.

- Test DB: TEST_DATABASE_URL (see .env.example), created if missing and migrated with
  scripts/migrate.py (000_schema.sql plus every later file, incl. D's 4??_*.sql, in name
  order). Read-side tables are truncated and reseeded before EVERY test: cheap at this size,
  and no test can leak rows (e.g. the rank > 50 filler users) into another.
- Fixed clock: FakeFeed. Injected by monkeypatching the module global `app.feed._feed`, which
  `app.feed.get_feed()` returns. That reaches read code however it gets the feed: by calling
  `get_feed()` at request time or via `Depends(get_feed)` (a dependency override is set too).
  If A's rewrite of app/feed renames `_feed`, setattr raises: a loud failure, not a silent one.
- Leaderboard cache: D3's 30 s cache must not leak between tests (each test reseeds, and some
  move `now`). If `app.read.leaderboard` exposes `clear_cache()`, it is called before each test.
- Auth: tokens come from app.auth.tokens.mint. No JWT is hard-coded.
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

import app.feed as feed_module
from app.auth.tokens import mint
from app.core.config import get_settings
from app.core.types import TrainObservation
from app.main import app
from tests.fixtures.seed.seed import seed

REPO_ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = REPO_ROOT / "contract" / "examples"
JWT_SECRET = "test-secret-for-d-read-tests-only-0123456789"

# Wed 2026-11-25 10:00 America/New_York (EST): see the table in seed.py.
NOW = datetime(2026, 11, 25, 15, 0, tzinfo=UTC)
# Wed 2026-11-25 02:55 local: still service day Tue 11-24.
EARLIER_NOW = datetime(2026, 11, 25, 7, 55, tzinfo=UTC)


def example(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def token_for(user_id: int) -> str:
    return mint(user_id)


def auth_headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_for(user_id)}"}


class FakeFeed:
    """FeedReader with a settable clock and no trains."""

    def __init__(self, now: datetime):
        self._now = now

    def set_now(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def snapshot_age_s(self) -> float:
        return 0.0

    def is_replay(self) -> bool:
        return False

    def trains_with_car(self, car_label: str, since: datetime) -> list[TrainObservation]:
        return []

    def train_history(
        self, vehicle_id: str, trip_id: str | None, since: datetime
    ) -> list[TrainObservation]:
        return []


def _load_migrate():
    path = REPO_ROOT / "scripts" / "migrate.py"
    spec = importlib.util.spec_from_file_location("tdex_migrate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.migrate


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = get_settings().test_database_url
    if not url:
        pytest.fail("TEST_DATABASE_URL is not set (see .env.example); read tests need Postgres")
    dbname = conninfo_to_dict(url)["dbname"]
    with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as conn:
        found = conn.execute("select 1 from pg_database where datname = %s", (dbname,))
        if not found.fetchone():
            conn.execute(sql.SQL("create database {}").format(sql.Identifier(dbname)))
    _load_migrate()(url)
    return url


@pytest.fixture
def db(test_db_url, monkeypatch):
    """Truncated and freshly seeded read-side tables. Yields (conn, ids)."""
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    with psycopg.connect(test_db_url, autocommit=True) as conn:
        conn.execute(
            "truncate coin_ledger, catches, cars, users, stations restart identity cascade"
        )
        ids = seed(conn)
        yield conn, ids


@pytest.fixture
def users(db) -> dict[str, int]:
    return db[1]["users"]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", JWT_SECRET)


@pytest.fixture(autouse=True)
def fake_feed(monkeypatch) -> FakeFeed:
    fake = FakeFeed(NOW)
    monkeypatch.setattr(feed_module, "_feed", fake)  # raising=True: fail loudly if renamed
    app.dependency_overrides[feed_module.get_feed] = lambda: fake
    yield fake
    app.dependency_overrides.pop(feed_module.get_feed, None)


@pytest.fixture(autouse=True)
def _clear_leaderboard_cache():
    try:
        lb = importlib.import_module("app.read.leaderboard")
    except ImportError:
        lb = None
    clear = getattr(lb, "clear_cache", None)
    if callable(clear):
        clear()
    yield
    if callable(clear):
        clear()


def _loop_factory():
    # psycopg's async driver cannot run on Windows' default ProactorEventLoop.
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop()
    return asyncio.new_event_loop()


@pytest.fixture
def client(db):
    # Depends on db so DATABASE_URL points at the test DB before the pool opens.
    with TestClient(app, backend_options={"loop_factory": _loop_factory}) as c:
        yield c
