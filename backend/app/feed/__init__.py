"""Feed interface (frozen in CLAUDE.md): get_feed(), get_stations(), async start(app),
async stop(app).

A2: get_feed() is the real LiveFeed. A4: get_stations() is the real StationIndexImpl, loaded
lazily from stations.json on first call (no file I/O at import; a bad file raises).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from app.core.config import get_settings
from app.core.types import FeedReader, StationIndex
from app.feed import run
from app.feed.reader import LiveFeed, utc_now
from app.feed.snapshot import Snapshot
from app.feed.stations import StationIndexImpl
from app.feed.stream import API_VERSION, VEHICLES_URL

log = logging.getLogger("app.feed")


_feed: LiveFeed = LiveFeed(snapshot=None, conninfo=None)  # no I/O at import
_task: asyncio.Task | None = None
_rarity_task: asyncio.Task | None = None  # only in the FEED_WRITE=1 process
_stations: StationIndex | None = None  # built on first get_stations()


def get_feed() -> FeedReader:
    return _feed


def get_stations() -> StationIndex:
    global _stations
    if _stations is None:
        _stations = StationIndexImpl.from_json()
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
        log.error("feed task %s died", task.get_name(), exc_info=exc)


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
    rarity_interval_s: float = 3600.0,
    rarity_job=None,
) -> None:
    global _feed, _task, _rarity_task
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
    if write:
        # Tiers are production-derived data: only the single writer (FEED_WRITE=1) runs them.
        from app.rarity.schedule import run_forever

        kwargs = {"job": rarity_job} if rarity_job is not None else {}
        _rarity_task = asyncio.create_task(
            run_forever(
                get_settings().require("database_url"),
                clock=lambda: get_feed().now(),
                interval_s=rarity_interval_s,
                **kwargs,
            ),
            name="rarity-schedule",
        )
        _rarity_task.add_done_callback(_on_done)
        log.info("rarity schedule started (every %.0fs)", rarity_interval_s)


async def stop(app) -> None:
    global _feed, _task, _rarity_task
    tasks = [t for t in (_task, _rarity_task) if t is not None]
    _task = _rarity_task = None
    for task in tasks:
        task.cancel()
    for task in tasks:
        # A task that already died was logged by _on_done; don't fail shutdown over it.
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
    close = getattr(_feed, "close", None)
    if callable(close):
        close()  # LiveFeed extra (closes its DB pool); not part of the FeedReader protocol
    _feed = LiveFeed(snapshot=None, conninfo=None)
