"""Standalone feed logger: python -m app.feed.run

Streams the MBTA V3 vehicles feed and writes car_observations. Refuses to start unless
FEED_WRITE=1 (single-writer invariant). Never logs the API key, headers or DATABASE_URL.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from collections.abc import Awaitable, Callable, Mapping

import httpx
import psycopg

from app.core.config import get_settings
from app.feed.stream import Backoff, ParseStats, event_rows, stream_events
from app.feed.writer import write_rows

log = logging.getLogger("app.feed.run")

FEED_PATH = "/vehicles?filter[route_type]=0,1"  # 0 = light rail (Green, Mattapan), 1 = heavy
FEED_URL = "https://api-v3.mbta.com" + FEED_PATH
MBTA_VERSION = "2026-11-06"
STATS_EVERY_S = 60.0
REFUSAL = "refusing to start: FEED_WRITE=1 is required (single-writer invariant)"

ClientFactory = Callable[[], httpx.AsyncClient]
ConnFactory = Callable[[], Awaitable[psycopg.AsyncConnection]]


def real_client_factory() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=90, write=10, pool=10))


def real_conn_factory() -> Awaitable[psycopg.AsyncConnection]:
    url = get_settings().require("database_url")
    return psycopg.AsyncConnection.connect(url, autocommit=True)


def feed_headers(api_key: str) -> dict[str, str]:
    return {
        "Accept": "text/event-stream",
        "x-api-key": api_key,
        "MBTA-Version": MBTA_VERSION,
    }


def _describe(exc: BaseException) -> str:
    """Exception class plus status/message. No headers, no URL credentials, no DSN."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{type(exc).__name__} status={exc.response.status_code}"
    if isinstance(exc, psycopg.Error):
        first = (str(exc).strip().splitlines() or [""])[0]
        return f"{type(exc).__name__}: {first[:200]}"
    msg = str(exc).strip().splitlines()
    return f"{type(exc).__name__}: {msg[0][:200]}" if msg else type(exc).__name__


def _fmt_counter(counter: Mapping[str, int]) -> str:
    return "{" + ",".join(f"{k}:{v}" for k, v in sorted(counter.items())) + "}"


def _stats_line(stats: ParseStats, inserted: int, window_s: float) -> str:
    return (
        f"stats window={window_s:.0f}s events={_fmt_counter(stats.events)} "
        f"rows_attempted={stats.rows} rows_inserted={inserted} "
        f"rows_by_route={_fmt_counter(stats.rows_by_route)} "
        f"skipped_empty_carriages={_fmt_counter(stats.skipped_empty_carriages)} "
        f"skipped_blank_labels={stats.skipped_blank_labels} "
        f"malformed_vehicles={stats.malformed_vehicles} "
        f"malformed_events={stats.malformed_events}"
    )


async def consume(
    client_factory: ClientFactory,
    conn_factory: ConnFactory,
    url: str,
    headers: Mapping[str, str],
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Run forever: stream -> rows -> DB, reconnecting whichever side failed."""
    backoff = Backoff()
    stats = ParseStats()
    inserted = 0
    window_start = clock()
    client: httpx.AsyncClient | None = None
    conn: psycopg.AsyncConnection | None = None
    try:
        while True:
            try:
                if conn is None:
                    conn = await conn_factory()
                if client is None:
                    client = client_factory()
                log.info("connecting to %s", FEED_PATH)
                async for event in stream_events(client, url, headers):
                    rows = event_rows(event, stats)
                    inserted += await write_rows(conn, rows)
                    if event.type == "reset":
                        backoff.reset()
                    now = clock()
                    if now - window_start >= STATS_EVERY_S:
                        log.info(_stats_line(stats, inserted, now - window_start))
                        stats, inserted, window_start = ParseStats(), 0, now
                reason = "stream ended by server"
            except httpx.HTTPError as exc:
                reason = f"http {_describe(exc)}"
                if client is not None:
                    await client.aclose()
                client = None
            except psycopg.OperationalError as exc:
                reason = f"db {_describe(exc)}"
                if conn is not None:
                    await conn.close()
                conn = None
            delay = backoff.next()
            log.warning("reconnect: %s; retrying in %.0fs", reason, delay)
            await sleep(delay)
    finally:
        if client is not None:
            await client.aclose()
        if conn is not None:
            await conn.close()


def main(
    client_factory: ClientFactory = real_client_factory,
    conn_factory: ConnFactory = real_conn_factory,
) -> None:
    # Guard first: no network or DB connection may be opened without FEED_WRITE=1.
    if os.environ.get("FEED_WRITE") != "1":
        print(REFUSAL, file=sys.stderr)
        raise SystemExit(2)

    api_key = get_settings().require("mbta_api_key")
    headers = feed_headers(api_key)
    coro = consume(client_factory, conn_factory, FEED_URL, headers)
    if sys.platform == "win32":
        # psycopg's async connection cannot run on the default Proactor loop.
        asyncio.run(coro, loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(coro)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stdout,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
