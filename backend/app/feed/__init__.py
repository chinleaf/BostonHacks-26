"""Feed interface (frozen in CLAUDE.md): get_feed(), get_stations(), async start(app),
async stop(app).

A2: get_feed() is the real LiveFeed. A4: get_stations() is the real StationIndexImpl, loaded
lazily from stations.json on first call (no file I/O at import; a bad file raises).
A7: FEED_MODE=replay installs a ReplayFeed on its own *_replay database (no stream, no writer).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path

from app.core.config import Settings, get_settings
from app.core.types import FeedReader, StationIndex
from app.feed import run
from app.feed.reader import LiveFeed, utc_now
from app.feed.snapshot import Snapshot
from app.feed.stations import StationIndexImpl
from app.feed.stream import API_VERSION, VEHICLES_URL

log = logging.getLogger("app.feed")


_feed: FeedReader = LiveFeed(snapshot=None, conninfo=None)  # no I/O at import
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
    if settings.feed_mode == "replay":
        await _start_replay(settings)
        return
    await _start(app, embedded=settings.feed_embedded, write=settings.feed_write)


REPLAY_DB_SUFFIX = "_replay"
BACKEND = Path(__file__).resolve().parents[2]


def _current_database(conninfo: str) -> str:
    import psycopg

    with psycopg.connect(conninfo, connect_timeout=5) as c:
        return c.execute("select current_database()").fetchone()[0]


async def _start_replay(settings: Settings) -> None:
    """FEED_MODE=replay: refuse loudly unless this is a reader-only process on a *_replay DB."""
    global _feed
    from psycopg.conninfo import conninfo_to_dict

    from app.feed.fixture import ReplayFeed

    if settings.feed_embedded or settings.feed_write:
        raise RuntimeError(
            "FEED_MODE=replay refuses FEED_EMBEDDED=1 / FEED_WRITE=1: replay has no live stream "
            "and no writer"
        )
    if not settings.replay_fixture or settings.replay_at is None:
        raise RuntimeError("FEED_MODE=replay needs REPLAY_FIXTURE and REPLAY_AT")
    conninfo = settings.require("database_url")
    name = conninfo_to_dict(conninfo).get("dbname")
    if not name or not name.endswith(REPLAY_DB_SUFFIX):
        raise RuntimeError(
            f"FEED_MODE=replay refuses database {name!r}: its name must end in _replay, so "
            "replayed catches never reach the real leaderboard"
        )
    actual = await asyncio.to_thread(_current_database, conninfo)
    if not actual.endswith(REPLAY_DB_SUFFIX):
        raise RuntimeError(
            f"FEED_MODE=replay refuses: connected to database {actual!r}, not *_replay"
        )
    path = Path(settings.replay_fixture)
    if not path.is_absolute():
        path = BACKEND / path
    replay = ReplayFeed(path, settings.replay_at)
    _feed = replay
    _ensure_logging()
    log.info(
        "replay mode: fixture=%s replay_at=%s playable=%.1f min db=%s",
        path.name,
        settings.replay_at.isoformat(),
        replay.playable.total_seconds() / 60,
        actual,
    )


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
