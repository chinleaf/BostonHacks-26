"""MBTA V3 vehicles SSE stream: line parser, event -> car_observations rows, backoff.

Pure parsing, no DB. `stream_events` is the only network code here and is async so A2 can run
the same consumer as an asyncio task inside the API.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

log = logging.getLogger(__name__)

KNOWN_EVENT_TYPES = frozenset({"reset", "add", "update", "remove"})


# --------------------------------------------------------------------------- SSE framing


@dataclass(frozen=True)
class SSEEvent:
    type: str
    data: str


class SSEParser:
    """Feed one line at a time; returns an SSEEvent when a blank line ends one."""

    def __init__(self) -> None:
        self._type: str | None = None
        self._data: list[str] = []

    def feed(self, line: str) -> SSEEvent | None:
        line = line.removesuffix("\r")
        if line == "":
            if self._type is None and not self._data:
                return None
            event = SSEEvent(type=self._type or "message", data="\n".join(self._data))
            self._type = None
            self._data = []
            return event
        if line.startswith(":"):
            return None  # keep-alive / comment
        name, sep, value = line.partition(":")
        if sep and value.startswith(" "):
            value = value[1:]
        if name == "event":
            self._type = value
        elif name == "data":
            self._data.append(value)
        # unknown fields (id, retry, ...) are ignored
        return None


# --------------------------------------------------------------------------- rows


@dataclass(frozen=True)
class ObsRow:
    """Exactly the columns of car_observations (000_schema.sql)."""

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
    events: Counter[str] = field(default_factory=Counter)
    rows: int = 0
    rows_by_route: Counter[str] = field(default_factory=Counter)
    skipped_empty_carriages: Counter[str] = field(default_factory=Counter)
    skipped_blank_labels: int = 0
    malformed_vehicles: int = 0
    malformed_events: int = 0


def _rel_id(vehicle: Mapping[str, Any], name: str) -> str | None:
    """relationships.<name>.data.id; None when the key is absent or data is null."""
    rels = vehicle.get("relationships")
    if rels is None:
        return None
    if not isinstance(rels, Mapping):
        raise TypeError("relationships is not an object")
    rel = rels.get(name)
    if rel is None:
        return None
    if not isinstance(rel, Mapping):
        raise TypeError(f"relationships.{name} is not an object")
    data = rel.get("data")
    if data is None:
        return None
    if not isinstance(data, Mapping):
        raise TypeError(f"relationships.{name}.data is not an object")
    rid = data.get("id")
    return None if rid is None else str(rid)


def _opt_float(value: Any) -> float | None:
    return None if value is None else float(value)


def _parse_ts(raw: Any) -> datetime:
    if not isinstance(raw, str):
        raise TypeError("updated_at is not a string")
    ts = datetime.fromisoformat(raw)
    if ts.tzinfo is None:
        raise ValueError("updated_at has no UTC offset")
    return ts.astimezone(UTC)


def vehicle_rows(vehicle: dict, stats: ParseStats) -> list[ObsRow]:
    """One row per carriage. Never raises for a malformed vehicle; counts it instead."""
    try:
        if not isinstance(vehicle, Mapping):
            raise TypeError("vehicle is not an object")
        attrs = vehicle["attributes"]
        if not isinstance(attrs, Mapping):
            raise TypeError("attributes is not an object")
        vehicle_id = vehicle["id"]
        if not isinstance(vehicle_id, str) or not vehicle_id:
            raise ValueError("vehicle id missing")
        ts = _parse_ts(attrs["updated_at"])  # KeyError if missing -> malformed
        route_id = _rel_id(vehicle, "route")
        trip_id = _rel_id(vehicle, "trip")
        stop_id = _rel_id(vehicle, "stop")
        status = attrs.get("current_status")
        current_status = None if status is None else str(status)
        lat = _opt_float(attrs.get("latitude"))
        lon = _opt_float(attrs.get("longitude"))
        carriages = attrs.get("carriages") or []
        if not isinstance(carriages, list):
            raise TypeError("carriages is not a list")

        rows: list[ObsRow] = []
        for carriage in carriages:
            if not isinstance(carriage, Mapping):
                raise TypeError("carriage is not an object")
            # Never attributes.label: that is a consist string, not a car number.
            label = carriage.get("label")
            if not isinstance(label, str) or label == "":
                stats.skipped_blank_labels += 1
                continue
            rows.append(
                ObsRow(
                    ts=ts,
                    car_label=label,  # verbatim: no int(), leading zeros kept
                    vehicle_id=vehicle_id,
                    trip_id=trip_id,
                    route_id=route_id,
                    stop_id=stop_id,
                    current_status=current_status,
                    lat=lat,
                    lon=lon,
                )
            )
    except (KeyError, TypeError, ValueError):
        stats.malformed_vehicles += 1
        return []

    route_key = route_id or "<none>"
    if not rows:
        stats.skipped_empty_carriages[route_key] += 1
        return []
    stats.rows += len(rows)
    stats.rows_by_route[route_key] += len(rows)
    return rows


def event_rows(event: SSEEvent, stats: ParseStats) -> list[ObsRow]:
    stats.events[event.type] += 1
    if event.type == "remove":
        return []  # A2's snapshot uses removes; A1 writes nothing
    if event.type not in KNOWN_EVENT_TYPES:
        if stats.events[event.type] == 1:
            log.warning("ignoring unknown SSE event type %r", event.type)
        return []
    try:
        payload = json.loads(event.data)
    except json.JSONDecodeError:
        stats.malformed_events += 1
        return []

    if event.type == "reset":
        if not isinstance(payload, list):
            stats.malformed_events += 1
            return []
        vehicles = payload
    else:  # add / update
        vehicles = [payload]

    rows: list[ObsRow] = []
    for vehicle in vehicles:
        rows.extend(vehicle_rows(vehicle, stats))
    return rows


# --------------------------------------------------------------------------- reconnect


class Backoff:
    """1, 2, 4 ... seconds, capped at 60. Pure: never sleeps."""

    def __init__(self, base: float = 1.0, cap: float = 60.0) -> None:
        self._base = base
        self._cap = cap
        self._attempt = 0

    def next(self) -> float:
        delay = min(self._cap, self._base * (2**self._attempt))
        if delay < self._cap:
            self._attempt += 1
        return delay

    def reset(self) -> None:
        self._attempt = 0


async def stream_events(
    client: httpx.AsyncClient, url: str, headers: Mapping[str, str]
) -> AsyncIterator[SSEEvent]:
    """Yield SSE events from one streaming GET. Raises httpx errors to the caller."""
    parser = SSEParser()
    async with client.stream("GET", url, headers=dict(headers)) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            event = parser.feed(line)
            if event is not None:
                yield event
