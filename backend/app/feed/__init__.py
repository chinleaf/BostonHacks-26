"""STUB (B1). A2 replaces this with the real LiveFeed, station index and lifecycle.

Interface (frozen in CLAUDE.md): get_feed(), get_stations(), async start(app), async stop(app).
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.types import FeedReader, Station, StationIndex, TrainObservation


class NullFeed:
    """No trains, age 0. now() is the only wall-clock read allowed outside A's LiveFeed."""

    def now(self) -> datetime:
        return datetime.now(UTC)

    def snapshot_age_s(self) -> float:
        return 0.0

    def is_replay(self) -> bool:
        return False

    def trains_with_car(self, car_label: str, since: datetime) -> list[TrainObservation]:
        return []

    def train_history(
        self, vehicle_id: str, trip_id: str | None, since: datetime
    ) -> list[TrainObservation]:
        return []


class EmptyStationIndex:
    def nearest(self, lat: float, lon: float) -> Station | None:
        return None

    def neighbors(self, parent_stop_id: str, hops: int = 1) -> set[str]:
        return {parent_stop_id}

    def parent_of(self, stop_id: str) -> str | None:
        return None


_feed: FeedReader = NullFeed()
_stations: StationIndex = EmptyStationIndex()


def get_feed() -> FeedReader:
    return _feed


def get_stations() -> StationIndex:
    return _stations


async def start(app) -> None:
    """No-op in the stub. A2 starts the stream consumer task here."""


async def stop(app) -> None:
    """No-op in the stub. A2 cancels and awaits the consumer task here."""
