from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from app import feed
from app.rarity.schedule import run_forever

T = datetime(2026, 11, 21, 22, 0, tzinfo=UTC)
SAMPLE = b"event: reset\ndata: []\n\n"


@pytest.mark.asyncio
async def test_schedule_survives_a_failed_run():
    calls: list[datetime] = []

    def stub(conninfo, now):
        calls.append(now)
        if len(calls) == 1:
            raise RuntimeError("first hour fails")

    task = asyncio.create_task(run_forever("unused", clock=lambda: T, interval_s=0.01, job=stub))
    try:
        for _ in range(300):
            if len(calls) >= 2 or task.done():
                break
            await asyncio.sleep(0.01)
        assert not task.done(), "schedule died after a failed run"
        assert len(calls) >= 2
        assert calls[0] == T
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


def client_factory():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=SAMPLE, headers={"content-type": "text/event-stream"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def hanging_conn_factory():
    await asyncio.Event().wait()  # never returns; stop() cancels it


def rarity_tasks() -> list[asyncio.Task]:
    return [t for t in asyncio.all_tasks() if t.get_name() == "rarity-schedule"]


@pytest.mark.asyncio
async def test_schedule_only_with_write(monkeypatch):
    monkeypatch.setenv("MBTA_API_KEY", "dummy-not-a-real-key")
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/never_test")
    calls: list = []

    def stub(conninfo, now):
        calls.append(now)

    common = {
        "client_factory": client_factory,
        "conn_factory": hanging_conn_factory,
        "url": "https://example.invalid/vehicles",
        "rarity_interval_s": 0.01,
        "rarity_job": stub,
    }
    try:
        await feed._start(None, embedded=True, write=False, **common)
        await asyncio.sleep(0.05)
        assert feed._rarity_task is None
        assert rarity_tasks() == []
        assert calls == []
    finally:
        await feed.stop(None)

    try:
        await feed._start(None, embedded=True, write=True, **common)
        task = feed._rarity_task
        assert task is not None and task.get_name() == "rarity-schedule"
        await asyncio.sleep(0.05)
        assert calls, "the schedule ran"
    finally:
        await feed.stop(None)
    assert task.done() and task.cancelled()
    assert feed._rarity_task is None
    assert rarity_tasks() == []
