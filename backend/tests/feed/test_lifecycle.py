"""feed.stop() relies only on the frozen FeedReader protocol for whatever sits in _feed.

D's tests (tests/read/conftest.py) monkeypatch app.feed._feed with a protocol-only fake and
run the app lifespan, so stop() must not assume LiveFeed extras such as close().
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app import feed
from app.feed.reader import LiveFeed

T = datetime(2026, 11, 21, 22, 0, tzinfo=UTC)


class ProtocolOnlyFeed:
    """Exactly the 5 FeedReader methods, nothing else."""

    def now(self):
        return T

    def snapshot_age_s(self):
        return 0.0

    def is_replay(self):
        return False

    def trains_with_car(self, car_label, since):
        return []

    def train_history(self, vehicle_id, trip_id, since):
        return []


class ClosableFeed(ProtocolOnlyFeed):
    def __init__(self) -> None:
        self.closed = 0

    def close(self) -> None:
        self.closed += 1


@pytest.mark.asyncio
async def test_stop_with_protocol_only_feed(monkeypatch):
    fake = ProtocolOnlyFeed()
    monkeypatch.setattr(feed, "_feed", fake)
    await feed.stop(None)
    fresh = feed.get_feed()
    assert isinstance(fresh, LiveFeed) and fresh is not fake


@pytest.mark.asyncio
async def test_stop_still_closes_livefeed(monkeypatch):
    fake = ClosableFeed()
    monkeypatch.setattr(feed, "_feed", fake)
    await feed.stop(None)
    assert fake.closed == 1
    assert isinstance(feed.get_feed(), LiveFeed)
