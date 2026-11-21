"""Fixtures for B2's sign-in tests: a migrated test DB, a TestClient, and a fake Apple JWKS.

The DB is TEST_DATABASE_URL (see .env.example). The database is created if missing and
migrated with scripts/migrate.py; `users` is truncated before every test that uses it.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.auth import apple
from app.core.config import get_settings
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[3]
JWT_SECRET = "test-secret-for-b2-auth-tests-only-0123456789"
BUNDLE_ID = "com.example.tdex.test"
KID = "test-kid-1"


def _load_migrate():
    spec = importlib.util.spec_from_file_location(
        "tdex_migrate", REPO_ROOT / "scripts" / "migrate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.migrate


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = get_settings().test_database_url
    if not url:
        pytest.fail("TEST_DATABASE_URL is not set (see .env.example); B2 tests need Postgres")
    params = conninfo_to_dict(url)
    dbname = params["dbname"]
    admin = make_conninfo(url, dbname="postgres")
    with psycopg.connect(admin, autocommit=True) as conn:
        exists = conn.execute("select 1 from pg_database where datname = %s", (dbname,)).fetchone()
        if not exists:
            conn.execute(sql.SQL("create database {}").format(sql.Identifier(dbname)))
    _load_migrate()(url)
    return url


@pytest.fixture
def db(test_db_url, monkeypatch):
    """A clean users table, with the app pointed at the test DB. Yields a sync connection."""
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    with psycopg.connect(test_db_url, autocommit=True) as conn:
        conn.execute("truncate coin_ledger, catches, users restart identity cascade")
        yield conn


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("APPLE_BUNDLE_ID", BUNDLE_ID)
    monkeypatch.delenv("DEV_AUTH", raising=False)


def _loop_factory():
    # psycopg's async driver cannot run on Windows' default ProactorEventLoop.
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop()
    return asyncio.new_event_loop()


@pytest.fixture
def client():
    # The lifespan closes the DB pool on exit, so each test gets a fresh pool.
    with TestClient(app, backend_options={"loop_factory": _loop_factory}) as c:
        yield c


# ---- fake Apple ------------------------------------------------------------------------------


def _new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def apple_key() -> rsa.RSAPrivateKey:
    return _new_key()


@pytest.fixture(scope="session")
def other_key() -> rsa.RSAPrivateKey:
    return _new_key()


class FakeJwks:
    """Stands in for the HTTP fetch of Apple's JWKS; counts calls."""

    def __init__(self, key: rsa.RSAPrivateKey):
        jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        jwk.update({"kid": KID, "alg": "RS256", "use": "sig"})
        self.document = {"keys": [jwk]}
        self.calls = 0

    async def __call__(self) -> dict:
        self.calls += 1
        return self.document


@pytest.fixture
def fake_jwks(apple_key, monkeypatch) -> FakeJwks:
    fake = FakeJwks(apple_key)
    monkeypatch.setattr(apple, "_fetch_jwks", fake)
    apple.clear_cache()
    yield fake
    apple.clear_cache()


def apple_token(
    key: rsa.RSAPrivateKey,
    *,
    sub: str = "001234.abcdef0123456789.0042",
    aud: str = BUNDLE_ID,
    iss: str = apple.APPLE_ISSUER,
    exp_delta: timedelta = timedelta(minutes=10),
    kid: str = KID,
) -> str:
    now = datetime.now(UTC)
    claims = {"iss": iss, "aud": aud, "sub": sub, "iat": now, "exp": now + exp_delta}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def users_count(conn: psycopg.Connection) -> int:
    return conn.execute("select count(*) from users").fetchone()[0]
