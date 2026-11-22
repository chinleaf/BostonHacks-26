"""B6a: verify()'s anti-cheat invariants on A3's real recorded hour.

B3 proved the eight checks on synthetic stations 1 km apart on a straight line. These tests
replay obs_20261121_21.jsonl.gz through FixtureFeed with A4's real StationIndexImpl (built from
the committed stations.json, no network or DB): real platform stop ids, real parents, real
branches and real train spacing. Facts are hard-coded from SCENARIOS.md (line numbers below)
and test_facts_match_scenarios_md keeps the two from drifting apart.

Run with -s to print one row per invariant: fact | fix_ts | now | expected | got | station_id |
min_distance_m.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.catch import thresholds as T
from app.catch.geo import haversine_m
from app.catch.router import feed_dep, stations_dep
from app.catch.verify import verify
from app.core.types import (
    COINS,
    CatchRequest,
    PriorCatch,
    ReasonCode,
    Tier,
    TrainObservation,
    Verdict,
)
from app.feed.fixture import FixtureFeed, load
from app.feed.stations import StationIndexImpl
from app.main import app
from tests.auth.conftest import _loop_factory
from tests.catch.conftest import auth

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "feed"
FIXTURE = FIXTURE_DIR / "obs_20261121_21.jsonl.gz"
SCENARIOS_MD = FIXTURE_DIR / "SCENARIOS.md"

MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
ACCURACY_M = 20.0


@dataclass(frozen=True)
class Fact:
    id: str
    car_label: str
    vehicle_id: str
    trip_id: str
    stop_id: str
    parent: str
    ts: str  # exactly as SCENARIOS.md writes it
    lat: float
    lon: float

    @property
    def t(self) -> datetime:
        return datetime.fromisoformat(self.ts)


# SCENARIOS.md "Facts (source of truth)" JSON block, the object whose "id" is on the line named.
MASTA = Fact(  # SCENARIOS.md line 28
    "orange-1406-masta",
    "1406",
    "O-548CC30F",
    "79808011",
    "70013",
    "place-masta",
    "2026-11-21T21:14:28+00:00",
    42.34086,
    -71.0841,
)
STATE_1406 = Fact(  # SCENARIOS.md line 44
    "orange-1406-state",
    "1406",
    "O-548CC30F",
    "79808011",
    "70023",
    "place-state",
    "2026-11-21T21:24:19+00:00",
    42.35881,
    -71.05775,
)
STATE_1448 = Fact(  # SCENARIOS.md line 60
    "orange-1448-state",
    "1448",
    "O-548CC845",
    "79807200",
    "70022",
    "place-state",
    "2026-11-21T21:31:11+00:00",
    42.35881,
    -71.05782,
)
STATE_1550 = Fact(  # SCENARIOS.md line 76
    "orange-1550-state",
    "1550",
    "O-548CC845",
    "79807200",
    "70022",
    "place-state",
    "2026-11-21T21:31:11+00:00",
    42.35881,
    -71.05782,
)
RESERVOIR = Fact(  # SCENARIOS.md line 92
    "green-d-3606-reservoir",
    "3606",
    "G-10036",
    "77656349",
    "70175",
    "place-rsmnl",
    "2026-11-21T21:21:29+00:00",
    42.33521,
    -71.14819,
)
FACTS = (MASTA, STATE_1406, STATE_1448, STATE_1550, RESERVOIR)

# Invariant 3's smallest whole-minute offset after which the fix is outside every observation's
# reach; pinned so a fixture or threshold change shows up as a diff, not a silent shift.
EXPECTED_K = 6


# --- helpers -------------------------------------------------------------------------------


@cache
def stations() -> StationIndexImpl:
    return StationIndexImpl.from_json()


@cache
def observations() -> tuple[TrainObservation, ...]:
    return tuple(load(FIXTURE))


class StaleFixtureFeed(FixtureFeed):
    """FixtureFeed whose snapshot is 90 s old; nothing else changes."""

    def snapshot_age_s(self) -> float:
        return 90.0


def request(
    fact: Fact,
    fix_ts: datetime,
    *,
    car_label: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> CatchRequest:
    return CatchRequest(
        car_label=car_label or fact.car_label,
        lat=fact.lat if lat is None else lat,
        lon=fact.lon if lon is None else lon,
        accuracy_m=ACCURACY_M,
        fix_ts=fix_ts,
        idempotency_key=uuid.uuid4(),
    )


def run(
    name: str,
    req: CatchRequest,
    now: datetime,
    expected: str,
    prior: list[PriorCatch] | None = None,
    feed_cls: type[FixtureFeed] = FixtureFeed,
) -> Verdict:
    assert any(req.car_label in o.car_labels for o in observations()), req.car_label
    v = verify(req, feed_cls(FIXTURE, at=now), stations(), prior or [], True, now)
    got = "accepted" if v.accepted else v.reason.value
    dist = "None" if v.min_distance_m is None else f"{v.min_distance_m:.0f}"
    print(
        f"\n{name} | {req.fix_ts:%H:%M:%S} | {now:%H:%M:%S} | {expected} | {got} | "
        f"{v.station_id} | {dist}"
    )
    return v


def train_obs(fact: Fact, start: datetime, end: datetime) -> list[TrainObservation]:
    return [
        o
        for o in observations()
        if (o.vehicle_id, o.trip_id) == (fact.vehicle_id, fact.trip_id) and start <= o.ts <= end
    ]


def out_of_reach(fact: Fact, at: Fact, fix_ts: datetime, now: datetime) -> bool:
    """No observation of fact's train in [fix_ts - WINDOW_BEFORE_FIX, now] is at a station
    within STATION_HOPS of `at`'s parent, or within RADIUS_M of `at`."""
    near = stations().neighbors(at.parent, T.STATION_HOPS)
    window = train_obs(fact, fix_ts - T.WINDOW_BEFORE_FIX, now)
    assert window, "the train must still be running, or this tests NOT_RUNNING instead"
    return all(
        stations().parent_of(o.stop_id) not in near
        and haversine_m(at.lat, at.lon, o.lat, o.lon) > T.RADIUS_M
        for o in window
    )


def accepted_prior(fact: Fact, fix_ts: datetime) -> PriorCatch:
    return PriorCatch(
        server_ts=fix_ts,
        fix_ts=fix_ts,
        car_label=fact.car_label,
        lat=fact.lat,
        lon=fact.lon,
        accepted=True,
        vehicle_id=fact.vehicle_id,
        trip_id=fact.trip_id,
    )


# --- facts are wired to SCENARIOS.md and the fixture ----------------------------------------


def test_facts_match_scenarios_md():
    text = SCENARIOS_MD.read_text(encoding="utf-8")
    assert FIXTURE.name in text
    for f in FACTS:
        start = text.index(f'"id": "{f.id}"')
        block = text[start : text.index("}", start)]
        for key, value in [
            ("car_label", f.car_label),
            ("vehicle_id", f.vehicle_id),
            ("trip_id", f.trip_id),
            ("stop_id", f.stop_id),
            ("parent_station_id", f.parent),
            ("ts", f.ts),
        ]:
            assert f'"{key}": "{value}"' in block, (f.id, key)
        assert f'"lat": {f.lat}' in block and f'"lon": {f.lon}' in block, f.id


@pytest.mark.parametrize("f", FACTS, ids=lambda f: f.id)
def test_fact_is_in_fixture_and_maps_to_its_parent(f):
    exact = [o for o in train_obs(f, f.t, f.t) if f.car_label in o.car_labels]
    assert [(o.stop_id, o.lat, o.lon) for o in exact] == [(f.stop_id, f.lat, f.lon)]
    assert f.stop_id != f.parent  # the feed reports a platform ...
    assert stations().parent_of(f.stop_id) == f.parent  # ... and A4 maps it to the parent


# --- 1. accept, with real parent mapping -----------------------------------------------------


def closest_in_time(f: Fact, fix_ts: datetime, now: datetime) -> TrainObservation:
    window = train_obs(f, fix_ts - T.WINDOW_BEFORE_FIX, now)
    return min(window, key=lambda o: abs((o.ts - fix_ts).total_seconds()))


@pytest.mark.parametrize("f", [MASTA, RESERVOIR], ids=lambda f: f.id)
def test_1_accept_at_stopped_at_maps_platform_to_parent(f):
    # fix_ts is the fact's own STOPPED_AT row, so the matched row is on the fact's platform.
    now = f.t + MIN
    assert closest_in_time(f, f.t, now).stop_id == f.stop_id
    v = run(f"1 {f.id} fix=t", request(f, f.t), now, "accepted")
    assert v.accepted, v.reason
    assert v.station_id == f.parent
    assert (v.vehicle_id, v.trip_id) == (f.vehicle_id, f.trip_id)


def test_1_accept_green_one_minute_later():
    f = RESERVOIR
    now, fix_ts = f.t + 2 * MIN, f.t + MIN
    assert closest_in_time(f, fix_ts, now).stop_id == f.stop_id  # still stopped at Reservoir
    v = run(f"1 {f.id} fix=t+1", request(f, fix_ts), now, "accepted")
    assert v.accepted, v.reason
    assert v.station_id == f.parent
    assert (v.vehicle_id, v.trip_id) == (f.vehicle_id, f.trip_id)


def test_1_accept_orange_one_minute_later_reports_next_stop():
    # Real data: the feed writes a row only when stop or status changes, and 1406 left
    # Massachusetts Avenue 66 s after STOPPED_AT. At t + 1 min the row closest in time is
    # 21:15:34 IN_TRANSIT_TO platform 70015 (Back Bay), so the catch is accepted at Back Bay,
    # one hop on, not at the player's station. Reported under B6a concerns.
    f = MASTA
    now, fix_ts = f.t + 2 * MIN, f.t + MIN
    nearest_row = closest_in_time(f, fix_ts, now)
    assert (nearest_row.stop_id, nearest_row.current_status) == ("70015", "IN_TRANSIT_TO")
    assert stations().parent_of("70015") == "place-bbsta"
    v = run(f"1 {f.id} fix=t+1", request(f, fix_ts), now, "accepted")
    assert v.accepted, v.reason
    assert v.station_id == "place-bbsta"
    assert v.station_id in stations().neighbors(f.parent, T.STATION_HOPS)
    assert (v.vehicle_id, v.trip_id) == (f.vehicle_id, f.trip_id)


def test_1_accept_by_station_rule_alone():
    # Player on Massachusetts Avenue's platform; in the whole window the train is reported at
    # Back Bay (one hop), always farther than RADIUS_M. Only the parent comparison accepts it.
    fix_ts = datetime.fromisoformat("2026-11-21T21:19:00+00:00")
    now = fix_ts + 30 * SEC
    window = train_obs(MASTA, fix_ts - T.WINDOW_BEFORE_FIX, now)
    near = stations().neighbors(MASTA.parent, T.STATION_HOPS)
    by_station = [o for o in window if stations().parent_of(o.stop_id) in near]
    assert by_station
    assert all(haversine_m(MASTA.lat, MASTA.lon, o.lat, o.lon) > T.RADIUS_M for o in window)
    assert {stations().parent_of(o.stop_id) for o in by_station} == {"place-bbsta"}

    v = run("1 masta, train at bbsta", request(MASTA, fix_ts), now, "accepted")
    assert v.accepted, v.reason
    assert v.station_id == "place-bbsta"


# --- 2. two stations away is TOO_FAR ---------------------------------------------------------


def test_2_two_stations_away_is_too_far():
    fix_ts, now = STATE_1406.t, STATE_1406.t + MIN
    assert out_of_reach(MASTA, MASTA, fix_ts, now)
    v = run("2 masta fix at state's ts", request(MASTA, fix_ts), now, "TOO_FAR")
    assert v.reason == ReasonCode.TOO_FAR
    assert v.min_distance_m is not None and v.min_distance_m > T.RADIUS_M


# --- 3. inside versus outside WINDOW_BEFORE_FIX ---------------------------------------------


def test_3_inside_window_accepts():
    fix_ts = MASTA.t + 2 * MIN
    now = fix_ts + 30 * SEC
    v = run("3 masta t1+2min", request(MASTA, fix_ts), now, "accepted")
    assert v.accepted, v.reason
    assert v.station_id in stations().neighbors(MASTA.parent, T.STATION_HOPS)


def test_3_smallest_k_outside_window_is_too_far():
    k = next(
        k
        for k in range(1, 30)
        if out_of_reach(MASTA, MASTA, MASTA.t + k * MIN, MASTA.t + k * MIN + 30 * SEC)
    )
    print(f"\n3 k = {k} min")
    assert k == EXPECTED_K

    fix_ts = MASTA.t + k * MIN
    v = run(f"3 masta t1+{k}min", request(MASTA, fix_ts), fix_ts + 30 * SEC, "TOO_FAR")
    assert v.reason == ReasonCode.TOO_FAR

    before = MASTA.t + (k - 1) * MIN
    v = run(f"3 masta t1+{k - 1}min", request(MASTA, before), before + 30 * SEC, "accepted")
    assert v.accepted, v.reason


# --- 4. SAME_TRAIN -----------------------------------------------------------------------------


def test_4_second_car_on_same_train_is_same_train():
    fix_ts = STATE_1448.t + 5 * MIN
    now = fix_ts + 10 * SEC
    pos = train_obs(STATE_1550, STATE_1448.t, fix_ts)[-1]  # the train's position at t + 5 min
    assert STATE_1550.car_label in pos.car_labels and STATE_1448.car_label in pos.car_labels
    req = request(STATE_1550, fix_ts, lat=pos.lat, lon=pos.lon)

    alone = verify(req, FixtureFeed(FIXTURE, at=now), stations(), [], True, now)
    assert alone.accepted, alone.reason  # without the prior it is a valid catch

    prior = [accepted_prior(STATE_1448, STATE_1448.t)]
    v = run("4 1550 after 1448", req, now, "SAME_TRAIN", prior)
    assert v.reason == ReasonCode.SAME_TRAIN
    assert (v.vehicle_id, v.trip_id) == (STATE_1448.vehicle_id, STATE_1448.trip_id)


# --- 5. TOO_FAST -------------------------------------------------------------------------------


def test_5_reservoir_then_state_two_minutes_later_is_too_fast():
    pa, pb = RESERVOIR, STATE_1406
    assert haversine_m(pa.lat, pa.lon, pb.lat, pb.lon) > T.MAX_SPEED_MPS * 120
    assert pa.vehicle_id != pb.vehicle_id and pa.car_label != pb.car_label
    now = pb.t + 30 * SEC
    req = request(pb, pb.t)

    alone = verify(req, FixtureFeed(FIXTURE, at=now), stations(), [], True, now)
    assert alone.accepted, alone.reason  # without the prior it is a valid catch

    prior = [accepted_prior(pa, pb.t - 2 * MIN)]
    v = run("5 reservoir -> state in 2 min", req, now, "TOO_FAST", prior)
    assert v.reason == ReasonCode.TOO_FAST


# --- 6. stale feed, old fix --------------------------------------------------------------------


def test_6_stale_feed():
    now = MASTA.t + 2 * MIN
    v = run(
        "6 masta, feed 90 s old",
        request(MASTA, MASTA.t + MIN),
        now,
        "FEED_STALE",
        feed_cls=StaleFixtureFeed,
    )
    assert v.reason == ReasonCode.FEED_STALE


def test_6_old_fix_is_stale_location():
    now = MASTA.t + 2 * MIN
    fix_ts = now - 11 * MIN
    recent = train_obs(MASTA, now - T.FIX_MAX_AGE, now)
    assert any(haversine_m(MASTA.lat, MASTA.lon, o.lat, o.lon) <= T.RADIUS_M for o in recent)
    v = run("6 masta, fix 11 min old", request(MASTA, fix_ts), now, "STALE_LOCATION")
    assert v.reason == ReasonCode.STALE_LOCATION


# --- 7. end to end: POST /catch on FixtureFeed ------------------------------------------------


@pytest.fixture
def fixture_client(db):
    s = stations().nearest(MASTA.lat, MASTA.lon)  # the real parent row, so station_name resolves
    assert s is not None and s.stop_id == MASTA.parent
    db.conn.execute(
        "insert into stations (stop_id, parent_stop_id, line, name, lat, lon)"
        " values (%s, null, 'orange', %s, %s, %s)",
        (s.stop_id, s.name, s.lat, s.lon),
    )
    db.conn.execute(
        "insert into cars (label, line, series, first_seen, tier)"
        " values (%s, 'orange', '14', %s, 'rare')",
        (MASTA.car_label, MASTA.t - timedelta(days=30)),
    )
    now = MASTA.t + MIN  # invariant 1's STOPPED_AT request: fix_ts = t
    app.dependency_overrides[feed_dep] = lambda: FixtureFeed(FIXTURE, at=now)
    app.dependency_overrides[stations_dep] = stations
    try:
        with TestClient(app, backend_options={"loop_factory": _loop_factory}) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def test_7_post_catch_end_to_end(db, fixture_client):
    body = {
        "car_label": MASTA.car_label,
        "lat": MASTA.lat,
        "lon": MASTA.lon,
        "accuracy_m": ACCURACY_M,
        "fix_ts": MASTA.t.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "idempotency_key": str(uuid.uuid4()),
    }
    r = fixture_client.post("/catch", json=body, headers=auth(db.token))
    assert r.status_code == 200, r.text
    got = r.json()
    print(
        f"\n7 POST /catch | {body['fix_ts']} | {MASTA.t + MIN:%H:%M:%S} | accepted | "
        f"{got['verdict']} | {got['station_id']} | n/a"
    )
    assert got["verdict"] == "accepted"
    assert got["station_id"] == MASTA.parent
    assert got["station_name"] == "Massachusetts Avenue"
    assert got["replay"] is True
    assert got["tier"] == "rare" and got["is_discovery"] is True
    rows = db.conn.execute(
        "select source, delta from coin_ledger where user_id = %s order by id", (db.user_id,)
    ).fetchall()
    rare = COINS[Tier.RARE]
    assert rows == [("catch", rare), ("discovery", 2 * rare)] and rare == 40
    assert got["coins_awarded"] == 3 * rare
