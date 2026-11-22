"""verify(): the whole anti-cheat, as one pure function.

No database, no HTTP, no clock: `now` is passed in (B4 passes get_feed().now()). Checks run in
ReasonCode declaration order and the first failure wins. The feed is read at most once per
method: one snapshot_age_s() and one trains_with_car() call; train_history is never used.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from app.catch import thresholds as T
from app.catch.geo import haversine_m
from app.core.types import (
    CatchRequest,
    FeedReader,
    PriorCatch,
    ReasonCode,
    Station,
    StationIndex,
    TrainObservation,
    Verdict,
)

_INF = float("inf")


def _distance(req: CatchRequest, o: TrainObservation) -> float | None:
    if o.lat is None or o.lon is None:
        return None
    return haversine_m(req.lat, req.lon, o.lat, o.lon)


def _min_distance(req: CatchRequest, observations: Iterable[TrainObservation]) -> float | None:
    distances = [d for o in observations if (d := _distance(req, o)) is not None]
    return min(distances) if distances else None


def _station_id(o: TrainObservation, stations: StationIndex) -> str | None:
    """Parent station of an observation: its stop's parent, else the nearest station."""
    if o.stop_id is not None:
        parent = stations.parent_of(o.stop_id)
        if parent is not None:
            return parent
    if o.lat is not None and o.lon is not None:
        nearest = stations.nearest(o.lat, o.lon)
        if nearest is not None:
            return nearest.stop_id
    return None


def _reject(
    reason: ReasonCode,
    min_distance_m: float | None = None,
    match: TrainObservation | None = None,
    stations: StationIndex | None = None,
) -> Verdict:
    return Verdict(
        accepted=False,
        reason=reason,
        vehicle_id=match.vehicle_id if match else None,
        trip_id=match.trip_id if match else None,
        station_id=_station_id(match, stations) if match and stations else None,
        min_distance_m=min_distance_m,
    )


def verify(req: CatchRequest, feed: FeedReader, stations: StationIndex,
           prior: list[PriorCatch], known_car: bool, now: datetime) -> Verdict:
    # 1. UNKNOWN_CAR
    if not known_car:
        return _reject(ReasonCode.UNKNOWN_CAR)

    # 2. FEED_STALE (exactly FEED_MAX_AGE_S passes)
    if feed.snapshot_age_s() > T.FEED_MAX_AGE_S:
        return _reject(ReasonCode.FEED_STALE)

    # One fetch covering both the running check and the oldest fix still allowed.
    since = now - max(T.RUNNING_LOOKBACK, T.FIX_MAX_AGE + T.WINDOW_BEFORE_FIX)
    obs = [o for o in feed.trains_with_car(req.car_label, since=since) if o.ts <= now]

    # 3. NOT_RUNNING
    if not any(o.ts >= now - T.RUNNING_LOOKBACK for o in obs):
        return _reject(ReasonCode.NOT_RUNNING)

    # From here on every verdict carries min_distance_m (B7 tunes thresholds from it).
    window = [o for o in obs if req.fix_ts - T.WINDOW_BEFORE_FIX <= o.ts <= now]
    min_distance_m = _min_distance(req, window)
    if min_distance_m is None:
        min_distance_m = _min_distance(req, obs)

    # 4. STALE_LOCATION (exactly FIX_MAX_AGE old passes)
    if now - req.fix_ts > T.FIX_MAX_AGE or req.fix_ts - now > T.FIX_MAX_FUTURE:
        return _reject(ReasonCode.STALE_LOCATION, min_distance_m)

    # 5. TOO_FAR. A poor fix widens the radius, but the client controls accuracy_m, so cap it.
    radius = min(max(T.RADIUS_M, T.ACCURACY_MULT * req.accuracy_m), T.ACCURACY_MULT * T.RADIUS_M)

    # Station rule only if the player is actually at a station; otherwise a fix far off the
    # line would still have a "nearest station" and match any train near it.
    near_stations: set[str] = set()
    p = stations.nearest(req.lat, req.lon)
    if p is not None and haversine_m(req.lat, req.lon, p.lat, p.lon) <= radius:
        near_stations = stations.neighbors(p.stop_id, T.STATION_HOPS)

    candidates: list[tuple[float, float, datetime, TrainObservation]] = []
    for o in window:
        d = _distance(req, o)
        by_distance = d is not None and d <= radius
        parent = stations.parent_of(o.stop_id) if o.stop_id is not None else None
        by_station = parent is not None and parent in near_stations
        if by_distance or by_station:
            gap = abs((o.ts - req.fix_ts).total_seconds())
            candidates.append((gap, _INF if d is None else d, o.ts, o))
    if not candidates:
        return _reject(ReasonCode.TOO_FAR, min_distance_m)
    match = min(candidates, key=lambda c: c[:3])[3]

    # 6. SAME_TRAIN: an accepted catch of a *different* car on this vehicle and trip.
    for pc in prior:
        if (
            pc.accepted
            and pc.car_label != req.car_label
            and abs(now - pc.server_ts) <= T.RIDE_WINDOW
            and (pc.vehicle_id, pc.trip_id) == (match.vehicle_id, match.trip_id)
        ):
            return _reject(ReasonCode.SAME_TRAIN, min_distance_m, match, stations)

    # 7. DUPLICATE: this car already caught within the ride window, whatever the trip.
    for pc in prior:
        if (
            pc.accepted
            and pc.car_label == req.car_label
            and abs(now - pc.server_ts) <= T.RIDE_WINDOW
        ):
            return _reject(ReasonCode.DUPLICATE, min_distance_m, match, stations)

    # 8. TOO_FAST: only accepted priors count. Their positions passed the proximity check, so
    # they're trustworthy. A rejected prior may just be a poor GPS fix, and PriorCatch carries no
    # accuracy to discount it with, so counting rejects could lock an honest player out.
    for pc in prior:
        if not pc.accepted:
            continue
        dt = abs(req.fix_ts - pc.fix_ts)
        if dt > T.RIDE_WINDOW:
            continue
        d = haversine_m(pc.lat, pc.lon, req.lat, req.lon)
        if d > T.RADIUS_M and d / max(dt.total_seconds(), 1.0) > T.MAX_SPEED_MPS:
            return _reject(ReasonCode.TOO_FAST, min_distance_m, match, stations)

    return Verdict(
        accepted=True,
        reason=None,
        vehicle_id=match.vehicle_id,
        trip_id=match.trip_id,
        station_id=_station_id(match, stations),
        min_distance_m=min_distance_m,
    )


# --- B8: station context for the app's "No T nearby" vs "Car invalid" ----------------------

# Reasons whose rejects carry nearest_station_id and train_here (contract/api.md, E1).
CONTEXT_REASONS = frozenset({ReasonCode.UNKNOWN_CAR, ReasonCode.NOT_RUNNING, ReasonCode.TOO_FAR})
# A train "here" is stopped at or pulling into a station; IN_TRANSIT_TO is between stations.
TRAIN_HERE_STATUSES = frozenset({"STOPPED_AT", "INCOMING_AT"})


@dataclass(frozen=True)
class StationContext:
    nearest_station_id: str | None
    train_here: bool


def _radius(req: CatchRequest) -> float:
    """verify()'s TOO_FAR radius. verify() keeps its own copy of this line (its body is
    frozen by B8); test_radius_helper_matches_verify proves the two agree."""
    return min(max(T.RADIUS_M, T.ACCURACY_MULT * req.accuracy_m), T.ACCURACY_MULT * T.RADIUS_M)


def _nearest_station(req: CatchRequest, stations: StationIndex) -> tuple[Station | None, bool]:
    """The parent station nearest the fix, and whether the fix is within _radius() of it."""
    p = stations.nearest(req.lat, req.lon)
    return p, p is not None and haversine_m(req.lat, req.lon, p.lat, p.lon) <= _radius(req)


def fix_is_valid(req: CatchRequest, now: datetime) -> bool:
    """The STALE_LOCATION rules: not older than FIX_MAX_AGE, not further ahead than FIX_MAX_FUTURE."""
    return not (now - req.fix_ts > T.FIX_MAX_AGE or req.fix_ts - now > T.FIX_MAX_FUTURE)


def station_context(req: CatchRequest, stations: StationIndex,
                    nearby: list[TrainObservation], now: datetime) -> StationContext | None:
    """Nearest parent station to the fix, and whether a train is at it or a neighbor.

    Pure. `nearby` is every observation the caller found at those stations; this function
    applies the window, status and station rules itself. None when the fix is invalid.
    """
    if not fix_is_valid(req, now):
        return None
    p, inside = _nearest_station(req, stations)
    if p is None:
        return StationContext(None, False)
    # Same guard as verify()'s station rule: a fix far off the line never sees "train here".
    if not inside:
        return StationContext(p.stop_id, False)
    near = stations.neighbors(p.stop_id, T.STATION_HOPS)
    start = req.fix_ts - T.WINDOW_BEFORE_FIX
    train_here = any(
        start <= o.ts <= now
        and o.current_status in TRAIN_HERE_STATUSES
        and o.stop_id is not None
        and stations.parent_of(o.stop_id) in near
        for o in nearby
    )
    return StationContext(p.stop_id, train_here)


# --- B9: an accepted catch is labelled with the player's station ---------------------------


def player_station(req: CatchRequest, stations: StationIndex, line: str | None) -> str | None:
    """The parent station nearest the player's fix, if the fix is within _radius() of it and
    that station serves the car's line; else None (the caller then keeps the matched station).

    Human decision (B9): underground, the last good fix is usually the boarding platform, so
    this reads as "where I caught it", unlike the train's reported (often next) stop. Pure.
    """
    p, inside = _nearest_station(req, stations)
    if p is None or not inside or line is None:
        return None
    if line not in {served.value for served in p.lines}:
        return None
    return p.stop_id
