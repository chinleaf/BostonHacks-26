"""In-memory live snapshot of the vehicles stream. Pure, no I/O.

State: vehicle_id -> TrainObservation, car_label -> vehicle_id, last_event_at.
The consumer mutates it on the event loop; a sync /catch handler may read it from a worker
thread, so every access goes through one lock. Readers get frozen TrainObservations only.
"""

from __future__ import annotations

import json
import math
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from app.core.types import TrainObservation
from app.feed.stream import ObsRow, SSEEvent

Clock = Callable[[], datetime]  # returns tz-aware UTC

_KNOWN = ("reset", "add", "update", "remove")


def observations_from_rows(rows: list[ObsRow]) -> dict[str, TrainObservation]:
    """Group per-carriage rows into one TrainObservation per vehicle, car_labels sorted."""
    labels: dict[str, list[str]] = {}
    first: dict[str, ObsRow] = {}
    for r in rows:
        labels.setdefault(r.vehicle_id, []).append(r.car_label)
        first.setdefault(r.vehicle_id, r)
    out: dict[str, TrainObservation] = {}
    for vid, r in first.items():
        out[vid] = TrainObservation(
            ts=r.ts.astimezone(UTC),
            vehicle_id=vid,
            trip_id=r.trip_id,
            route_id=r.route_id,
            stop_id=r.stop_id,
            current_status=r.current_status,
            lat=r.lat,
            lon=r.lon,
            car_labels=tuple(sorted(set(labels[vid]))),
        )
    return out


def _event_id(data: str) -> str | None:
    try:
        payload = json.loads(data)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    vid = payload.get("id")
    return vid if isinstance(vid, str) and vid else None


class Snapshot:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._vehicles: dict[str, TrainObservation] = {}
        self._cars: dict[str, str] = {}
        self._last_event_at: datetime | None = None

    # --- mutation (consumer only) -------------------------------------------------------

    def _drop_locked(self, vehicle_id: str) -> None:
        self._vehicles.pop(vehicle_id, None)
        stale = [car for car, vid in self._cars.items() if vid == vehicle_id]
        for car in stale:
            del self._cars[car]

    def apply(self, event: SSEEvent, rows: list[ObsRow]) -> None:
        if event.type not in _KNOWN:
            return
        with self._lock:
            if event.type == "reset":
                vehicles = observations_from_rows(rows)
                self._vehicles = vehicles
                self._cars = {car: vid for vid, obs in vehicles.items() for car in obs.car_labels}
            elif event.type == "remove":
                vid = _event_id(event.data)
                if vid is None:
                    return  # unparseable: change nothing
                self._drop_locked(vid)
            else:  # add / update
                vehicles = observations_from_rows(rows)
                if not vehicles:
                    vid = _event_id(event.data)
                    if vid is None:
                        return  # unparseable: change nothing, not even last_event_at
                    self._drop_locked(vid)
                for vid, obs in vehicles.items():
                    self._drop_locked(vid)
                    self._vehicles[vid] = obs
                    for car in obs.car_labels:
                        self._cars[car] = vid
            self._last_event_at = self._clock()

    # --- reads (any thread) -------------------------------------------------------------

    def vehicle_for_car(self, car_label: str) -> TrainObservation | None:
        with self._lock:
            vid = self._cars.get(car_label)
            return None if vid is None else self._vehicles.get(vid)

    def vehicle(self, vehicle_id: str) -> TrainObservation | None:
        with self._lock:
            return self._vehicles.get(vehicle_id)

    def age_s(self) -> float:
        with self._lock:
            last = self._last_event_at
        if last is None:
            return math.inf
        return (self._clock() - last).total_seconds()

    def counts(self) -> tuple[int, int]:
        with self._lock:
            return len(self._vehicles), len(self._cars)

    @property
    def last_event_at(self) -> datetime | None:
        with self._lock:
            return self._last_event_at
