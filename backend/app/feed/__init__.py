"""Feed interface (frozen in CLAUDE.md): get_feed(), get_stations(), async start(app),
async stop(app).

A2: get_feed() is the real LiveFeed. The station index is still B1's stub (A4 replaces it).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from app.core.config import get_settings
from app.core.types import FeedReader, Station, StationIndex
from app.feed import run
from app.feed.reader import LiveFeed, utc_now
from app.feed.snapshot import Snapshot
from app.feed.stream import API_VERSION, VEHICLES_URL

log = logging.getLogger("app.feed")


class EmptyStationIndex:
    def nearest(self, lat: float, lon: float) -> Station | None:
        return None

    def neighbors(self, parent_stop_id: str, hops: int = 1) -> set[str]:
        return {parent_stop_id}

    def parent_of(self, stop_id: str) -> str | None:
        return None


_feed: LiveFeed = LiveFeed(snapshot=None, conninfo=None)  # no I/O at import
_task: asyncio.Task | None = None
_stations: StationIndex = EmptyStationIndex()


def get_feed() -> FeedReader:
    return _feed


def get_stations() -> StationIndex:
    return _stations


def _ensure_logging() -> None:
    feed_log = logging.getLogger("app.feed")
    if not feed_log.handlers and not logging.getLogger().handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        feed_log.addHandler(handler)
        feed_log.setLevel(logging.INFO)


def _on_done(task: asyncio.Task) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        log.error("feed consumer died; snapshot age will grow (FEED_STALE)", exc_info=exc)


async def start(app) -> None:
    settings = get_settings()
    await _start(app, embedded=settings.feed_embedded, write=settings.feed_write)


async def _start(
    app,
    *,
    embedded: bool,
    write: bool,
    client_factory: run.ClientFactory = run.real_client,
    conn_factory: run.ConnFactory = run.real_conn,
    url: str = VEHICLES_URL,
) -> None:
    global _feed, _task
    if not embedded:
        return  # DB-only feed, infinite age
    api_key = get_settings().mbta_api_key
    if not api_key:
        raise RuntimeError("FEED_EMBEDDED=1 needs MBTA_API_KEY")
    _ensure_logging()
    headers = {
        "Accept": "text/event-stream",
        "x-api-key": api_key,
        "MBTA-Version": API_VERSION,
    }
    snapshot = Snapshot(utc_now)
    _feed = LiveFeed(snapshot, None)
    _task = asyncio.create_task(
        run.consume(
            client_factory=client_factory,
            conn_factory=conn_factory if write else None,
            snapshot=snapshot,
            url=url,
            headers=headers,
        ),
        name="feed-consumer",
    )
    _task.add_done_callback(_on_done)
    log.info("embedded feed consumer started (write=%s)", write)


async def stop(app) -> None:
    global _feed, _task
    task, _task = _task, None
    if task is not None:
        task.cancel()
        # A consumer that already died was logged by _on_done; don't fail shutdown over it.
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
    _feed.close()
    _feed = LiveFeed(snapshot=None, conninfo=None)
