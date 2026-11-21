from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta

from app.feed.snapshot import Snapshot
from app.feed.stream import ParseStats, SSEEvent, event_rows

T = datetime(2026, 11, 21, 19, 0, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, t: datetime = T) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


def vehicle(vid: str, labels: list[str], updated_at: str = "2026-11-21T14:00:00-05:00") -> dict:
    return {
        "id": vid,
        "type": "vehicle",
        "attributes": {
            "carriages": [{"label": lab} for lab in labels],
            "current_status": "STOPPED_AT",
            "latitude": 42.35,
            "longitude": -71.06,
            "updated_at": updated_at,
        },
        "relationships": {
            "route": {"data": {"id": "Red", "type": "route"}},
            "trip": {"data": {"id": "t1", "type": "trip"}},
            "stop": {"data": {"id": "70075", "type": "stop"}},
        },
    }


def apply(snap: Snapshot, etype: str, payload) -> None:
    event = SSEEvent(type=etype, data=json.dumps(payload))
    snap.apply(event, event_rows(event, ParseStats()))


def test_remove_drops_car():
    snap = Snapshot(FakeClock())
    apply(snap, "reset", [vehicle("V1", ["a", "b"])])
    assert snap.vehicle_for_car("a").vehicle_id == "V1"
    apply(snap, "remove", {"id": "V1", "type": "vehicle"})
    assert snap.vehicle_for_car("a") is None
    assert snap.counts() == (0, 0)


def test_reset_missing_vehicle_removed():
    snap = Snapshot(FakeClock())
    apply(snap, "reset", [vehicle("V1", ["a"]), vehicle("V2", ["c", "d"])])
    assert snap.counts() == (2, 3)
    apply(snap, "reset", [vehicle("V1", ["a"])])
    assert snap.vehicle("V2") is None
    assert snap.vehicle_for_car("c") is None
    assert snap.vehicle_for_car("d") is None
    assert snap.counts() == (1, 1)


def test_update_repoints_cars():
    snap = Snapshot(FakeClock())
    apply(snap, "reset", [vehicle("V1", ["a", "b"])])
    apply(snap, "update", vehicle("V1", ["c", "b"], updated_at="2026-11-21T14:00:30-05:00"))
    assert snap.vehicle_for_car("a") is None
    assert snap.vehicle_for_car("c").vehicle_id == "V1"
    assert snap.vehicle("V1").car_labels == ("b", "c")  # sorted
    assert snap.counts() == (1, 2)


def test_age_uses_injected_clock():
    clock = FakeClock(T)
    snap = Snapshot(clock)
    assert snap.age_s() == math.inf
    apply(snap, "reset", [vehicle("V1", ["a"])])
    assert snap.last_event_at == T
    clock.t = T + timedelta(seconds=42)
    assert snap.age_s() == 42.0
