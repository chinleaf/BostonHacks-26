"""Hourly rarity schedule. Runs only in the single writer process (FEED_WRITE=1).

Run once immediately, then every interval_s. Each run is the sync job on its own short-lived
connection in a worker thread, so the event loop never blocks. A failed run is logged
(exception type and sqlstate only, never the message or the conninfo) and the loop goes on.
No top-level import of app.feed (import cycle); the clock is passed in.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime

import psycopg

from app.rarity.job import Result, run_job_once

log = logging.getLogger("app.feed.rarity")  # under app.feed, so the feed's log handler shows it

Job = Callable[[str, datetime], Result | None]


def _reason(exc: BaseException) -> str:
    if isinstance(exc, psycopg.Error):
        return f"{type(exc).__name__} sqlstate={exc.sqlstate}"
    return type(exc).__name__


async def run_forever(
    conninfo: str,
    clock: Callable[[], datetime],
    interval_s: float = 3600.0,
    job: Job = run_job_once,
) -> None:
    while True:
        try:
            result = await asyncio.to_thread(job, conninfo, clock())
            if result is None:
                log.info("rarity: no observations")
            else:
                log.info("rarity: %s", " | ".join(result.lines()))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 -- one bad hour must not kill the schedule
            log.warning("rarity run failed: %s; next try in %.0fs", _reason(exc), interval_s)
        await asyncio.sleep(interval_s)
