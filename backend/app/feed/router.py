"""GET /health: the truth about the feed, measured where the effect lands (invariant 7).

- snapshot_age_s / last_event_at / cars_in_snapshot: the live snapshot /catch uses.
- observations_last_5m: rows that actually reached car_observations, counted in the DB.
- replay: feed.is_replay().

Works with any FeedReader (LiveFeed, FixtureFeed, a test fake): only the protocol is assumed,
and the snapshot is a LiveFeed extra read through getattr (the A2b lesson). The clock is
feed.now(), never the wall clock, so replay counts the right window. No auth.
"""

from __future__ import annotations

import logging
import math
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import psycopg
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.db import get_conn
from app.core.types import ApiError
from app.feed import get_feed

log = logging.getLogger("app.feed.health")

router = APIRouter()

# JSON has no Infinity and C decodes snapshot_age_s as a non-optional Double, so "no feed at
# all" (infinite age) is reported as one day. Anything over 60 s already means FEED_STALE.
MAX_REPORTED_AGE_S = 86400.0
WINDOW = timedelta(minutes=5)

# Opened inside the handler, never via Depends(get_conn) (same pattern as app/read).
connection = asynccontextmanager(get_conn)

_COUNT = "select count(*) from car_observations where ts > %(since)s and ts <= %(now)s"


def _iso_z(ts: datetime | None) -> str | None:
    """House timestamp format: UTC, YYYY-MM-DDTHH:MM:SSZ, fraction truncated."""
    if ts is None:
        return None
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _reported_age(age: float) -> float:
    if math.isnan(age):
        return MAX_REPORTED_AGE_S
    return float(round(min(age, MAX_REPORTED_AGE_S), 1))  # always a float (contract)


@router.get("/health")
async def health() -> JSONResponse:
    feed = get_feed()
    age = feed.snapshot_age_s()
    snap = getattr(feed, "snapshot", None)  # LiveFeed extra; protocol-only feeds have none
    # ReplayFeed extra: its DB rows are in fixture time, so count the recorded window there.
    db_now = getattr(feed, "recorded_now", feed.now)()
    try:
        async with connection() as conn:
            cur = await conn.execute(_COUNT, {"since": db_now - WINDOW, "now": db_now})
            (observations,) = await cur.fetchone()
    except psycopg.Error as exc:  # includes psycopg_pool.PoolTimeout
        log.warning(
            "health: DB unavailable: %s sqlstate=%s",
            type(exc).__name__,
            getattr(exc, "sqlstate", None),
        )
        raise ApiError(503, "DB_UNAVAILABLE", "Database unavailable") from None
    return JSONResponse(
        {
            "snapshot_age_s": _reported_age(age),
            "last_event_at": _iso_z(snap.last_event_at) if snap is not None else None,
            "cars_in_snapshot": snap.counts()[1] if snap is not None else 0,
            "observations_last_5m": observations,
            "replay": feed.is_replay(),
        }
    )
