"""Shared types, frozen at M0. All datetimes are tz-aware UTC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID


class Line(StrEnum):
    RED = "red"
    ORANGE = "orange"
    BLUE = "blue"
    GREEN = "green"
    MATTAPAN = "mattapan"


class Tier(StrEnum):
    COMMON = "common"
    UNCOMMON = "uncommon"
    RARE = "rare"
    EPIC = "epic"
    LEGENDARY = "legendary"


COINS: dict[Tier, int] = {
    Tier.COMMON: 10,
    Tier.UNCOMMON: 20,
    Tier.RARE: 40,
    Tier.EPIC: 80,
    Tier.LEGENDARY: 200,
}
DISCOVERY_MULTIPLIER = 3  # total for a discovery; ledger stores base + a 'discovery' row of 2x base


class ReasonCode(StrEnum):  # declaration order IS the check order; first failure wins
    UNKNOWN_CAR = "UNKNOWN_CAR"
    FEED_STALE = "FEED_STALE"
    NOT_RUNNING = "NOT_RUNNING"
    STALE_LOCATION = "STALE_LOCATION"
    TOO_FAR = "TOO_FAR"
    SAME_TRAIN = "SAME_TRAIN"
    DUPLICATE = "DUPLICATE"
    TOO_FAST = "TOO_FAST"


@dataclass(frozen=True)
class TrainObservation:
    ts: datetime
    vehicle_id: str
    trip_id: str | None
    route_id: str | None
    stop_id: str | None
    current_status: str | None
    lat: float | None
    lon: float | None
    car_labels: tuple[str, ...]  # carriages on this vehicle at ts


@dataclass(frozen=True)
class Station:  # always a parent station
    stop_id: str
    name: str
    lat: float
    lon: float
    lines: frozenset[Line]


@dataclass(frozen=True)
class CatchRequest:
    car_label: str
    lat: float
    lon: float
    accuracy_m: float
    fix_ts: datetime
    idempotency_key: UUID
    is_simulated: bool = False


@dataclass(frozen=True)
class PriorCatch:  # one of this user's earlier catches, for verify()
    server_ts: datetime
    fix_ts: datetime
    car_label: str
    lat: float
    lon: float
    accepted: bool
    vehicle_id: str | None
    trip_id: str | None


@dataclass(frozen=True)
class Verdict:
    accepted: bool
    reason: ReasonCode | None
    vehicle_id: str | None
    trip_id: str | None
    station_id: str | None
    min_distance_m: float | None


class ApiError(Exception):  # rendered by main.py as {"error": {"code", "message"}}
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


# The protocols below are copied verbatim from CLAUDE.md.
# backend/app/core/types.py — the protocols, as frozen at M0
class FeedReader(Protocol):
    def now(self) -> datetime: ...                    # the ONLY source of "now" for catch and read code
    def snapshot_age_s(self) -> float: ...
    def is_replay(self) -> bool: ...
    def trains_with_car(self, car_label: str, since: datetime) -> list[TrainObservation]: ...
    def train_history(self, vehicle_id: str, trip_id: str | None, since: datetime) -> list[TrainObservation]: ...

class StationIndex(Protocol):
    def nearest(self, lat: float, lon: float) -> Station | None: ...
    def neighbors(self, parent_stop_id: str, hops: int = 1) -> set[str]: ...   # includes itself
    def parent_of(self, stop_id: str) -> str | None: ...                     # platform stop id -> parent station id
