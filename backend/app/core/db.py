"""Database access.

One lazily opened async pool for the API: A2's stream consumer shares the event loop, so DB
calls must not block it. Tests that never touch the DB never open the pool.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import psycopg
from psycopg_pool import AsyncConnectionPool

from app.core.config import get_settings

_pool: AsyncConnectionPool | None = None
_lock = asyncio.Lock()


async def _get_pool() -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        async with _lock:
            if _pool is None:
                url = get_settings().require("database_url")
                pool = AsyncConnectionPool(url, open=False)
                await pool.open()
                _pool = pool
    return _pool


async def get_conn() -> AsyncIterator[psycopg.AsyncConnection]:
    """FastAPI dependency yielding a pooled AsyncConnection."""
    pool = await _get_pool()
    async with pool.connection() as conn:
        yield conn


async def close() -> None:
    """Close the pool if it was ever opened."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def connect() -> psycopg.Connection:
    """Sync connection for CLIs and jobs."""
    return psycopg.connect(get_settings().require("database_url"))
