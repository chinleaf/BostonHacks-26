"""Standalone feed logger: python -m app.feed.run

The single writer of car_observations. Refuses to start unless FEED_WRITE=1.
Never logs the API key, request headers or DATABASE_URL.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import httpx
import psycopg

from app.feed.snapshot import Snapshot
from app.feed.stream import (
    API_VERSION,
    VEHICLES_URL,
    Backoff,
    ParseStats,
    event_rows,
    stream_events,
)
from app.feed.writer import write_rows

log = logging.getLogger("app.feed.run")

REFUSAL = "refusing to start: FEED_WRITE=1 is required (single-writer invariant)"
STATS_EVERY_S = 60.0

ClientFactory = Callable[[], httpx.AsyncClient]
ConnFactory = Callable[[], Awaitable[psycopg.AsyncConnection]]


def _safe_target(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + (f"?{parts.query}" if parts.query else "")


def _reason(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{type(exc).__name__} status={exc.response.status_code}"
    if isinstance(exc, psycopg.Error):
        # sqlstate only: psycopg messages can echo connection parameters.
        return f"{type(exc).__name__} sqlstate={exc.sqlstate}"
    return type(exc).__name__


class _Totals:
    def __init__(self) -> None:
        self.attempted = 0
        self.inserted = 0


def _stats_line(stats: ParseStats, totals: _Totals, snapshot: Snapshot | None = None) -> str:
    events = ",".join(f"{k}={v}" for k, v in sorted(stats.events.items())) or "none"
    skipped = (
        ",".join(f"{k}={v}" for k, v in sorted(stats.skipped_empty_carriages.items(), key=str))
        or "none"
    )
    line = (
        f"stats events[{events}] rows_attempted={totals.attempted} "
        f"rows_inserted={totals.inserted} skipped_empty_carriages[{skipped}] "
        f"malformed_vehicles={stats.malformed_vehicles} malformed_events={stats.malformed_events}"
    )
    if snapshot is not None:
        vehicles, cars = snapshot.counts()
        line += (
            f" snapshot_vehicles={vehicles} snapshot_cars={cars} "
            f"snapshot_age_s={snapshot.age_s():.1f}"
        )
    return line


def real_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=90, write=10, pool=10))


async def real_conn() -> psycopg.AsyncConnection:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise SystemExit("DATABASE_URL is not set")
    return await psycopg.AsyncConnection.connect(url, autocommit=True)


async def main(
    client_factory: ClientFactory = real_client,
    conn_factory: ConnFactory = real_conn,
    url: str = VEHICLES_URL,
    rarity_interval_s: float = 3600.0,
) -> None:
    if os.environ.get("FEED_WRITE") != "1":
        print(REFUSAL, file=sys.stderr)
        raise SystemExit(2)

    api_key = os.environ.get("MBTA_API_KEY", "").strip()
    if not api_key:
        print("refusing to start: MBTA_API_KEY is not set", file=sys.stderr)
        raise SystemExit(2)
    headers = {
        "Accept": "text/event-stream",
        "x-api-key": api_key,
        "MBTA-Version": API_VERSION,
    }

    # The single writer also owns tiers: run the hourly rarity schedule beside the stream.
    # If the schedule ever ends the logger keeps going; if consume ends, the schedule stops.
    rarity = None
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if db_url:
        from app.feed import get_feed
        from app.rarity.schedule import run_forever

        rarity = asyncio.create_task(
            run_forever(db_url, clock=lambda: get_feed().now(), interval_s=rarity_interval_s),
            name="rarity-schedule",
        )
        log.info("rarity schedule started (every %.0fs)", rarity_interval_s)
    try:
        await consume(
            client_factory=client_factory,
            conn_factory=conn_factory,
            snapshot=None,
            url=url,
            headers=headers,
        )
    finally:
        if rarity is not None:
            rarity.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await rarity


async def consume(
    *,
    client_factory: ClientFactory,
    conn_factory: ConnFactory | None,
    snapshot: Snapshot | None,
    url: str,
    headers: dict[str, str],
) -> None:
    """Stream events forever: rows -> snapshot (if any) -> DB (if conn_factory), with
    reconnect and backoff. conn_factory=None never opens a DB connection (FEED_WRITE=0)."""
    stats = ParseStats()
    totals = _Totals()
    backoff = Backoff()
    conn = await conn_factory() if conn_factory is not None else None
    client = client_factory()
    last_stats = time.monotonic()
    log.info("connecting to %s (MBTA-Version %s)", _safe_target(url), API_VERSION)
    try:
        while True:
            try:
                async for event in stream_events(client, url, headers):
                    rows = event_rows(event, stats)
                    # Snapshot first, so /catch sees a train even if the DB write is slow.
                    if snapshot is not None:
                        snapshot.apply(event, rows)
                    inserted = 0
                    if conn is not None:
                        inserted = await write_rows(conn, rows)
                    totals.attempted += len(rows)
                    totals.inserted += inserted
                    if event.type == "reset":
                        if conn is not None:
                            log.info("reset written: attempted=%d inserted=%d", len(rows), inserted)
                        else:
                            log.info("reset applied (no writer): rows=%d", len(rows))
                        backoff.reset()
                    now = time.monotonic()
                    if now - last_stats >= STATS_EVERY_S:
                        log.info(_stats_line(stats, totals, snapshot))
                        last_stats = now
                # Server closed the stream cleanly; treat it as a reconnect.
                raise httpx.RemoteProtocolError("stream ended")
            except httpx.HTTPError as exc:
                delay = backoff.next()
                log.warning("reconnect: %s; retrying in %.0fs", _reason(exc), delay)
                await asyncio.sleep(delay)
                await client.aclose()
                client = client_factory()
            except psycopg.OperationalError as exc:
                if conn_factory is None:
                    raise
                delay = backoff.next()
                log.warning("reconnect db: %s; retrying in %.0fs", _reason(exc), delay)
                await asyncio.sleep(delay)
                try:
                    if conn is not None:
                        await conn.close()
                except psycopg.Error:
                    pass
                try:
                    conn = await conn_factory()
                except psycopg.OperationalError as exc2:
                    log.warning("reconnect db failed: %s", _reason(exc2))
    finally:
        log.info(_stats_line(stats, totals, snapshot))
        await client.aclose()
        if conn is not None:
            await conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # httpx logs full request URLs at INFO; keep it quiet so nothing sensitive leaks.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    # psycopg async needs a selector loop on Windows (the default there is proactor).
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    # Local test knob only (not a setting): shorten the rarity interval for a live check.
    interval = float(os.environ.get("RARITY_INTERVAL_S", "").strip() or 3600.0)
    try:
        asyncio.run(main(rarity_interval_s=interval), loop_factory=loop_factory)
    except KeyboardInterrupt:
        pass
