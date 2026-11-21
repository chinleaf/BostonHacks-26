"""Fixtures for B4's POST /catch tests: a seeded test DB, fake feed and stations, a client.

The session fixture never drops the database (B2's fixtures may hold connections to it): it
creates tdex_test if missing and runs the idempotent migrate. Each test truncates and seeds.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.auth.tokens import mint
from app.catch.router import feed_dep, stations_dep
from app.core.config import get_settings
from app.main import app
from tests.auth.conftest import _load_migrate, _loop_factory
from tests.catch.fakes import NOW, STATIONS, FakeFeed, FakeStations, fix, obs

JWT_SECRET = "test-secret-for-b4-catch-tests-only-0123456789"
SEEDED_STATIONS = ("S0", "S1", "S2")


@dataclass
class ClockedFeed(FakeFeed):
    """FakeFeed with a fixed clock: the router reads feed.now() once; verify() never does."""

    clock: datetime = NOW

    def now(self) -> datetime:
        return self.clock


@pytest.fixture(scope="session")
def catch_db_url() -> str:
    url = get_settings().test_database_url
    if not url:
        pytest.fail("TEST_DATABASE_URL is not set (see .env.example); B4 tests need Postgres")
    dbname = conninfo_to_dict(url)["dbname"]
    with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as conn:
        if not conn.execute("select 1 from pg_database where datname = %s", (dbname,)).fetchone():
            conn.execute(sql.SQL("create database {}").format(sql.Identifier(dbname)))
    _load_migrate()(url)
    return url


@dataclass
class Seeded:
    conn: psycopg.Connection
    user_id: int
    token: str

    def count(self, table: str) -> int:
        return self.conn.execute(sql.SQL("select count(*) from {}").format(sql.Identifier(table))
                                 ).fetchone()[0]

    def add_user(self, handle: str) -> tuple[int, str]:
        uid = self.conn.execute(
            "insert into users (auth_sub, handle) values (%s, %s) returning id",
            (f"dev:{handle}", handle),
        ).fetchone()[0]
        return uid, mint(uid)


@pytest.fixture
def db(catch_db_url, monkeypatch) -> Seeded:
    monkeypatch.setenv("DATABASE_URL", catch_db_url)
    monkeypatch.setenv("JWT_SECRET", JWT_SECRET)
    with psycopg.connect(catch_db_url, autocommit=True) as conn:
        conn.execute("truncate coin_ledger, catches, cars, stations, users restart identity cascade")
        user_id = conn.execute(
            "insert into users (auth_sub, handle) values ('dev:btest', 'btest') returning id"
        ).fetchone()[0]
        for label in ("1704", "1705"):
            conn.execute(
                "insert into cars (label, line, series, first_seen, tier)"
                " values (%s, 'red', '17', %s, 'rare')",
                (label, NOW - timedelta(days=30)),
            )
        for sid in SEEDED_STATIONS:
            s = STATIONS[sid]
            conn.execute(
                "insert into stations (stop_id, parent_stop_id, line, name, lat, lon)"
                " values (%s, null, 'red', %s, %s, %s)",
                (sid, s.name, s.lat, s.lon),
            )
        yield Seeded(conn, user_id, mint(user_id))


@pytest.fixture
def feed() -> ClockedFeed:
    """A train (V1/T1, cars 1704 and 1705) stopped at S0 one minute before NOW."""
    return ClockedFeed([obs(-1, "S0")])


@pytest.fixture
def overrides(feed):
    app.dependency_overrides[feed_dep] = lambda: feed
    app.dependency_overrides[stations_dep] = FakeStations
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client(db, overrides):
    with TestClient(app, backend_options={"loop_factory": _loop_factory}) as c:
        yield c


def payload(
    station: str = "S0",
    t_min: float = -1,
    car_label: str = "1704",
    key: uuid.UUID | None = None,
    accuracy_m: float = 20.0,
) -> dict:
    """A valid request body at a station, with a fresh idempotency key."""
    req = fix(station, t_min, accuracy_m=accuracy_m, car_label=car_label)
    return {
        "car_label": car_label,
        "lat": req.lat,
        "lon": req.lon,
        "accuracy_m": accuracy_m,
        "fix_ts": req.fix_ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "idempotency_key": str(key or uuid.uuid4()),
    }


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
