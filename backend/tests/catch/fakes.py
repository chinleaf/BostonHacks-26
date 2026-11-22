"""Synthetic feed and stations for verify() tests and verify_cli. No real coordinates.

Stations S0..S9 sit on lat 42.0, consecutive ones 1000 m apart by haversine_m. FAR is
15 000 m due north of S0 and has no neighbors but itself. Each parent Sx has platforms
Sx-p1 and Sx-p2. Times are given as minutes relative to NOW.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.catch.geo import EARTH_RADIUS_M, haversine_m
from app.core.types import CatchRequest, Line, PriorCatch, Station, TrainObservation

NOW = datetime(2026, 11, 21, 17, 0, tzinfo=UTC)
LINE_LAT = 42.0
SPACING_M = 1000.0


def _lon_offset_for(lat: float, meters: float) -> float:
    """Degrees of longitude whose haversine distance at `lat` is exactly `meters`."""
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if haversine_m(lat, 0.0, lat, mid) < meters:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def point(base: str | tuple[float, float], east_m: float = 0.0, north_m: float = 0.0):
    """(lat, lon) at a station (or lat/lon), moved north then east by the given metres."""
    if isinstance(base, str):
        lat, lon = STATIONS[base].lat, STATIONS[base].lon
    else:
        lat, lon = base
    lat = lat + math.degrees(north_m / EARTH_RADIUS_M)
    if east_m:
        lon = lon + math.copysign(_lon_offset_for(lat, abs(east_m)), east_m)
    return lat, lon


_STEP = _lon_offset_for(LINE_LAT, SPACING_M)
STATIONS: dict[str, Station] = {
    f"S{i}": Station(f"S{i}", f"Station {i}", LINE_LAT, i * _STEP, frozenset({Line.RED}))
    for i in range(10)
}
STATIONS["FAR"] = Station(
    "FAR",
    "Far Away",
    LINE_LAT + math.degrees(15_000.0 / EARTH_RADIUS_M),
    0.0,
    frozenset({Line.RED}),
)


class FakeStations:
    """StationIndex over STATIONS."""

    def nearest(self, lat: float, lon: float) -> Station | None:
        return min(STATIONS.values(), key=lambda s: haversine_m(lat, lon, s.lat, s.lon))

    def neighbors(self, parent_stop_id: str, hops: int = 1) -> set[str]:
        if parent_stop_id.startswith("S") and parent_stop_id[1:].isdigit():
            i = int(parent_stop_id[1:])
            return {f"S{j}" for j in range(max(0, i - hops), min(9, i + hops) + 1)}
        return {parent_stop_id}

    def parent_of(self, stop_id: str) -> str | None:
        if stop_id in STATIONS:
            return stop_id
        base, _, platform = stop_id.rpartition("-")
        if base in STATIONS and platform in ("p1", "p2"):
            return base
        return None


@dataclass
class FakeFeed:
    """FeedReader over a fixed list of observations. Reading the clock is a test failure."""

    observations: list[TrainObservation] = field(default_factory=list)
    age_s: float = 0.0
    replay: bool = False
    since_calls: list[datetime] = field(default_factory=list)
    age_calls: int = 0
    history_calls: int = 0

    def now(self) -> datetime:
        raise AssertionError("verify must not read the clock")

    def snapshot_age_s(self) -> float:
        self.age_calls += 1
        return self.age_s

    def is_replay(self) -> bool:
        return self.replay

    def trains_with_car(self, car_label: str, since: datetime) -> list[TrainObservation]:
        """Every observation since `since` of each (vehicle, trip) that carried the car."""
        self.since_calls.append(since)
        pairs = {
            (o.vehicle_id, o.trip_id)
            for o in self.observations
            if o.ts >= since and car_label in o.car_labels
        }
        return sorted(
            (o for o in self.observations if o.ts >= since and (o.vehicle_id, o.trip_id) in pairs),
            key=lambda o: o.ts,
        )

    def train_history(self, vehicle_id, trip_id, since) -> list[TrainObservation]:
        self.history_calls += 1
        return []


def at(t_min: float, now: datetime = NOW) -> datetime:
    return now + timedelta(minutes=t_min)


def obs(
    t_min: float,
    station: str,
    vehicle: str = "V1",
    trip: str | None = "T1",
    cars: tuple[str, ...] = ("1704", "1705"),
    platform: int = 1,
    now: datetime = NOW,
    status: str = "STOPPED_AT",
) -> TrainObservation:
    """An observation at a station's coordinates, reporting one of its platforms."""
    s = STATIONS[station]
    return TrainObservation(
        ts=at(t_min, now),
        vehicle_id=vehicle,
        trip_id=trip,
        route_id="Red",
        stop_id=f"{station}-p{platform}",
        current_status=status,
        lat=s.lat,
        lon=s.lon,
        car_labels=tuple(cars),
    )


def obs_at(
    t_min: float,
    lat: float,
    lon: float,
    vehicle: str = "V1",
    trip: str | None = "T1",
    cars: tuple[str, ...] = ("1704", "1705"),
    now: datetime = NOW,
) -> TrainObservation:
    """An observation at an arbitrary position, with no stop_id."""
    return TrainObservation(
        ts=at(t_min, now),
        vehicle_id=vehicle,
        trip_id=trip,
        route_id="Red",
        stop_id=None,
        current_status="IN_TRANSIT_TO",
        lat=lat,
        lon=lon,
        car_labels=tuple(cars),
    )


def fix(
    station_or_latlon: str | tuple[float, float],
    t_min: float,
    accuracy_m: float = 20.0,
    offset_east_m: float = 0.0,
    offset_north_m: float = 0.0,
    car_label: str = "1704",
) -> CatchRequest:
    lat, lon = point(station_or_latlon, offset_east_m, offset_north_m)
    return CatchRequest(
        car_label=car_label,
        lat=lat,
        lon=lon,
        accuracy_m=accuracy_m,
        fix_ts=at(t_min),
        idempotency_key=uuid.uuid4(),
    )


def prior(
    t_min: float,
    station_or_latlon: str | tuple[float, float],
    car_label: str = "1705",
    accepted: bool = True,
    vehicle: str | None = "V1",
    trip: str | None = "T1",
    offset_east_m: float = 0.0,
    offset_north_m: float = 0.0,
) -> PriorCatch:
    """An earlier catch whose fix and server time are both at t_min."""
    lat, lon = point(station_or_latlon, offset_east_m, offset_north_m)
    return PriorCatch(
        server_ts=at(t_min),
        fix_ts=at(t_min),
        car_label=car_label,
        lat=lat,
        lon=lon,
        accepted=accepted,
        vehicle_id=vehicle if accepted else None,
        trip_id=trip if accepted else None,
    )
