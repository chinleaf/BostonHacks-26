"""DB fixtures for feed tests.

Uses TEST_DATABASE_URL (B1's convention in .env.example). The database is created if
missing and migrated with scripts/migrate.py. Safety: the database name must end in
_test. No silent skips: an unreachable DB fails the test with a clear message.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
import pytest_asyncio
from psycopg import sql

REPO = Path(__file__).resolve().parents[3]
DEFAULT_TEST_URL = "postgresql://tdex:tdex@localhost:5432/tdex_test"


def _test_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "").strip() or DEFAULT_TEST_URL
    dbname = urlsplit(url).path.lstrip("/")
    assert dbname.endswith("_test"), (
        f"refusing to run DB tests against database {dbname!r}: name must end in _test"
    )
    return url


def _load_migrate():
    spec = importlib.util.spec_from_file_location("tdex_migrate", REPO / "scripts" / "migrate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = _test_url()
    parts = urlsplit(url)
    dbname = parts.path.lstrip("/")
    admin_url = urlunsplit(parts._replace(path="/postgres"))
    try:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as conn:
            exists = conn.execute(
                "select 1 from pg_database where datname = %s", (dbname,)
            ).fetchone()
            if not exists:
                conn.execute(sql.SQL("create database {}").format(sql.Identifier(dbname)))
    except psycopg.OperationalError as exc:
        pytest.fail(
            f"test DB unreachable ({type(exc).__name__}); run `make db-up` first",
            pytrace=False,
        )
    _load_migrate().migrate(url)
    return url


if sys.platform == "win32":
    # psycopg's async connection cannot use Windows' default proactor loop. Defined only on
    # Windows, so Linux/macOS hosts keep pytest-asyncio's default loop untouched.
    @pytest.fixture(scope="session")
    def event_loop_policy():
        return asyncio.WindowsSelectorEventLoopPolicy()


@pytest_asyncio.fixture
async def conn(test_db_url):
    c = await psycopg.AsyncConnection.connect(test_db_url, autocommit=True)
    await c.execute("truncate car_observations")
    await c.execute("truncate cars")  # stations is migration-seeded: never truncated
    try:
        yield c
    finally:
        await c.close()
