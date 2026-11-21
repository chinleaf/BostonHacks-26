"""Feed test fixtures. DB tests use TEST_DATABASE_URL (B1's convention in .env.example).

Safety: the database name must end in `_test`. An unreachable DB fails loudly; never skips.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

REPO_ROOT = Path(__file__).resolve().parents[3]

if sys.platform == "win32":
    # psycopg's async connection cannot run on Windows' default Proactor loop.
    def pytest_asyncio_loop_factories(config, item):
        return {"selector": asyncio.SelectorEventLoop}


def _load_migrate():
    spec = importlib.util.spec_from_file_location(
        "tdex_migrate", REPO_ROOT / "scripts" / "migrate.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.migrate


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.fail("TEST_DATABASE_URL is not set (see .env.example); DB tests cannot run")
    dbname = conninfo_to_dict(url).get("dbname") or ""
    if not dbname.endswith("_test"):
        pytest.fail(f"refusing to run DB tests against database {dbname!r}: name must end in _test")

    admin_url = make_conninfo(url, dbname="postgres")
    try:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as admin:
            exists = admin.execute("select 1 from pg_database where datname = %s", (dbname,))
            if exists.fetchone() is None:
                admin.execute(sql.SQL("create database {}").format(sql.Identifier(dbname)))
    except psycopg.OperationalError as exc:
        pytest.fail(f"test database server unreachable ({type(exc).__name__}); run `make db-up`")

    _load_migrate()(url)
    return url


@pytest.fixture
async def db_conn(test_db_url):
    conn = await psycopg.AsyncConnection.connect(test_db_url, autocommit=True)
    try:
        dbname = (await (await conn.execute("select current_database()")).fetchone())[0]
        assert dbname.endswith("_test"), f"connected to {dbname!r}, not a _test database"
        await conn.execute("truncate car_observations")
        yield conn
    finally:
        await conn.close()
