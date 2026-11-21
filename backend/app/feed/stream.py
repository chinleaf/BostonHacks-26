"""MBTA V3 vehicles SSE stream: parsing and row extraction. Pure, no DB.

Each vehicle event becomes one ObsRow per carriage. The carriage label is the number printed
inside the car; the vehicle's own attributes.label is a consist string and is never used.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime

import httpx

log = logging.getLogger(__name__)

VEHICLES_URL = "https://api-v3.mbta.com/vehicles?filter[route_type]=0,1"
API_VERSION = "2026-11-06"


@dataclass(frozen=True)
class SSEEvent:
    type: str
    data: str


class SSEParser:
    """Line-at-a-time Server-Sent Events parser."""

    def __init__(self) -> None:
        self._type = ""
        self._data: list[str] = []

    def feed(self, line: str) -> SSEEvent | None:
        line = line.removesuffix("\r")
        if line == "":
            if not self._type and not self._data:
                return None
            event = SSEEvent(type=self._type or "message", data="\n".join(self._data))
            self._type = ""
            self._data = []
            return event
        if line.startswith(":"):
            return None
        name, sep, value = line.partition(":")
        if sep and value.startswith(" "):
            value = value[1:]
        if name == "event":
            self._type = value
        elif name == "data":
            self._data.append(value)
        return None


@dataclass(frozen=True)
class ObsRow:
    ts: datetime
    car_label: str
    vehicle_id: str
    trip_id: str | None
    route_id: str | None
    stop_id: str | None
    current_status: str | None
    lat: float | None
    lon: float | None


@dataclass
class ParseStats:
    events: Counter = field(default_factory=Counter)
    rows: int = 0
    skipped_empty_carriages: Counter = field(default_factory=Counter)
    malformed_vehicles: int = 0
    malformed_events: int = 0


def _rel_id(vehicle: dict, name: str) -> str | None:
    rel = (vehicle.get("relationships") or {}).get(name)
    if not rel:
        return None
    data = rel.get("data")
    if not data:
        return None
    return data.get("id")


def vehicle_rows(vehicle: dict, stats: ParseStats) -> list[ObsRow]:
    try:
        attrs = vehicle["attributes"]
        ts = datetime.fromisoformat(attrs["updated_at"])
        if ts.tzinfo is None:
            raise ValueError("updated_at has no UTC offset")
        vehicle_id = vehicle["id"]
        route_id = _rel_id(vehicle, "route")
        trip_id = _rel_id(vehicle, "trip")
        stop_id = _rel_id(vehicle, "stop")
        carriages = attrs.get("carriages") or []
        if not carriages:
            stats.skipped_empty_carriages[route_id] += 1
            return []
        rows = [
            ObsRow(
                ts=ts,
                car_label=c["label"],
                vehicle_id=vehicle_id,
                trip_id=trip_id,
                route_id=route_id,
                stop_id=stop_id,
                current_status=attrs.get("current_status"),
                lat=attrs.get("latitude"),
                lon=attrs.get("longitude"),
            )
            for c in carriages
            if c.get("label")
        ]
    except (KeyError, TypeError, ValueError):
        stats.malformed_vehicles += 1
        return []
    stats.rows += len(rows)
    return rows


_unknown_logged: set[str] = set()


def event_rows(event: SSEEvent, stats: ParseStats) -> list[ObsRow]:
    stats.events[event.type] += 1
    if event.type not in ("reset", "add", "update"):
        if event.type != "remove" and event.type not in _unknown_logged:
            _unknown_logged.add(event.type)
            log.warning("ignoring unknown SSE event type %r", event.type)
        return []
    try:
        payload = json.loads(event.data)
    except json.JSONDecodeError:
        stats.malformed_events += 1
        return []
    vehicles = payload if event.type == "reset" else [payload]
    if not isinstance(vehicles, list):
        stats.malformed_events += 1
        return []
    rows: list[ObsRow] = []
    for v in vehicles:
        rows.extend(vehicle_rows(v, stats))
    return rows


class Backoff:
    """Reconnect delays 1, 2, 4 ... capped at 60 s. Pure; the caller sleeps."""

    def __init__(self, base: float = 1.0, cap: float = 60.0) -> None:
        self._base = base
        self._cap = cap
        self._n = 0

    def next(self) -> float:
        delay = min(self._cap, self._base * (2**self._n))
        if delay < self._cap:
            self._n += 1
        return delay

    def reset(self) -> None:
        self._n = 0


async def stream_events(
    client: httpx.AsyncClient, url: str, headers: dict[str, str]
) -> AsyncIterator[SSEEvent]:
    parser = SSEParser()
    async with client.stream("GET", url, headers=headers) as resp:
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            event = parser.feed(line)
            if event is not None:
                yield event
