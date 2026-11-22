"""verify(): one test per reason code, the six plan invariants, ordering, boundaries, guards.

Boundaries are expressed through the thresholds constants, so B7's tuned values keep these
tests meaningful.
"""

from __future__ import annotations

import copy
import itertools
from datetime import timedelta
from pathlib import Path

import pytest

from app.catch import thresholds as T
from app.catch.geo import haversine_m
from app.catch.verify import (
    StationContext,
    _radius,
    player_station,
    station_context,
    verify,
)
from app.catch.verify_cli import run
from app.core.types import Line, ReasonCode, Station
from tests.catch.fakes import (
    NOW,
    STATIONS,
    FakeFeed,
    FakeStations,
    fix,
    obs,
    obs_at,
    point,
    prior,
)

SCENARIOS = Path(__file__).with_name("scenarios.json")
MIN = 1.0  # one minute, in t_min units
SEC = 1 / 60  # one second, in t_min units


def check(req, observations=(), priors=(), *, known_car=True, age_s=0.0):
    feed = FakeFeed(list(observations), age_s=age_s)
    return verify(req, feed, FakeStations(), list(priors), known_car, NOW)


def reason(verdict) -> str:
    return "ACCEPTED" if verdict.accepted else verdict.reason.value


def at_s0_now():
    """A fresh fix at S0 with the car stopped right there: passes every check."""
    return fix("S0", -1), [obs(-1, "S0")]


# --- geometry ---------------------------------------------------------------------------


def test_fake_station_geometry():
    s0, s1, far = STATIONS["S0"], STATIONS["S1"], STATIONS["FAR"]
    assert haversine_m(s0.lat, s0.lon, s1.lat, s1.lon) == pytest.approx(1000, abs=1)
    assert haversine_m(s0.lat, s0.lon, far.lat, far.lon) == pytest.approx(15_000, abs=1)
    for i in range(9):
        a, b = STATIONS[f"S{i}"], STATIONS[f"S{i + 1}"]
        assert haversine_m(a.lat, a.lon, b.lat, b.lon) == pytest.approx(1000, abs=1)


def test_point_offsets_are_exact():
    lat, lon = point("S4", east_m=123.0, north_m=5000.0)
    north = point("S4", north_m=5000.0)
    assert haversine_m(*north, lat, lon) == pytest.approx(123.0, abs=0.01)
    s4 = STATIONS["S4"]
    assert haversine_m(s4.lat, s4.lon, *north) == pytest.approx(5000.0, abs=0.01)


# --- one test per reason code -----------------------------------------------------------


def test_accepted_happy_path_reports_parent_station():
    v = check(fix("S0", -1), [obs(-1, "S0", platform=2)])
    assert v.accepted and v.reason is None
    assert (v.vehicle_id, v.trip_id, v.station_id) == ("V1", "T1", "S0")
    assert v.min_distance_m == pytest.approx(0.0, abs=0.01)


def test_unknown_car():
    req, o = at_s0_now()
    assert reason(check(req, o, known_car=False)) == "UNKNOWN_CAR"


def test_feed_stale():
    req, o = at_s0_now()
    assert reason(check(req, o, age_s=90)) == "FEED_STALE"


def test_not_running():
    assert reason(check(fix("S0", -1), [obs(-11, "S0")])) == "NOT_RUNNING"


@pytest.mark.parametrize("fix_t_min", [-11, 2], ids=["11_min_old", "2_min_in_future"])
def test_stale_location(fix_t_min):
    v = check(fix("S0", fix_t_min), [obs(-1, "S0")])
    assert reason(v) == "STALE_LOCATION"


def test_too_far():
    assert reason(check(fix("S0", -1), [obs(-1, "S2")])) == "TOO_FAR"


def test_same_train():
    req, o = at_s0_now()
    v = check(req, o, [prior(-6, "S0", car_label="1705")])
    assert reason(v) == "SAME_TRAIN"
    assert (v.vehicle_id, v.trip_id, v.station_id) == ("V1", "T1", "S0")


def test_duplicate():
    req, o = at_s0_now()
    assert reason(check(req, o, [prior(-10, "S0", car_label="1704", trip="T0")])) == "DUPLICATE"


def test_too_fast():
    req = fix("FAR", -1)
    o = [obs(-1, "FAR", vehicle="V9", trip="T9", cars=("1704",))]
    assert reason(check(req, o, [prior(-3, "S0", vehicle="V2", trip="T2")])) == "TOO_FAST"


# --- the six plan invariants ------------------------------------------------------------


def test_inv1_car_two_stations_away_whole_window():
    observations = [obs(t, "S2") for t in (-4, -3, -2, -1, 0)]
    v = check(fix("S0", -1), observations)
    assert reason(v) == "TOO_FAR"
    assert v.min_distance_m == pytest.approx(2000, abs=1)


def test_inv2_stopped_at_players_station_2_min_before_fix():
    # fix at -1: train at S0 at -3 (2 min before fix), at S3 from -2 (1 min before) onward.
    observations = [obs(-3, "S0"), obs(-2, "S3"), obs(-1, "S3"), obs(0, "S3")]
    v = check(fix("S0", -1), observations)
    assert v.accepted
    assert v.station_id == "S0"


def test_inv2_passed_players_station_5_min_before_fix():
    # fix at -1: S0 at -6 (5 before), S1 at -5 (4 before), S2 at -4 (3 before), S3 after.
    # The window opens at -4, so S1 (a station-rule neighbor of S0) is already outside it.
    observations = [obs(-6, "S0"), obs(-5, "S1"), obs(-4, "S2")]
    observations += [obs(t, "S3") for t in (-3, -2, -1, 0)]
    assert reason(check(fix("S0", -1), observations)) == "TOO_FAR"


def test_inv3_second_car_same_train_and_trip_5_min_later():
    v = check(fix("S0", -1), [obs(-1, "S0")], [prior(-6, "S0", car_label="1705")])
    assert reason(v) == "SAME_TRAIN"


def test_inv4_teleport_s0_then_far_2_min_later():
    req = fix("FAR", -1)
    o = [obs(-1, "FAR", vehicle="V9", trip="T9", cars=("1704",))]
    v = check(req, o, [prior(-3, "S0", car_label="1705", vehicle="V2", trip="T2")])
    assert reason(v) == "TOO_FAST"


def test_too_fast_ignores_rejected_prior_so_honest_player_is_not_locked_out():
    # A rejected attempt with a poor fix 1.5 km east of S0, 30 s before a good fix at S0:
    # 1500 m / 30 s = 50 m/s would read as a jump, but a rejected position isn't trusted.
    poor = prior(-1.5, "S0", car_label="1705", accepted=False, offset_east_m=1500)
    assert haversine_m(poor.lat, poor.lon, STATIONS["S0"].lat, STATIONS["S0"].lon) > T.RADIUS_M
    assert 1500 / 30 > T.MAX_SPEED_MPS
    v = check(fix("S0", -1), [obs(-1, "S0")], [poor])
    assert v.accepted, v


def test_too_fast_still_catches_teleport_after_accepted_prior():
    req = fix("FAR", -1)
    o = [obs(-1, "FAR", vehicle="V9", trip="T9", cars=("1704",))]
    accepted_at_s0 = prior(-3, "S0", car_label="1705", accepted=True, vehicle="V2", trip="T2")
    assert accepted_at_s0.accepted
    assert reason(check(req, o, [accepted_at_s0])) == "TOO_FAST"


def test_inv5_feed_age_90s_is_feed_stale():
    req, o = at_s0_now()
    assert reason(check(req, o, age_s=90)) == "FEED_STALE"


def test_inv6_old_fix_is_stale_even_with_train_right_there():
    v = check(fix("S0", -11), [obs(-11, "S0"), obs(-1, "S0")])
    assert reason(v) == "STALE_LOCATION"


# --- ordering: each adjacent pair of codes, request fails both, first one wins -----------


def _both(first: ReasonCode):
    c = ReasonCode
    base_req, base_obs = at_s0_now()
    if first is c.UNKNOWN_CAR:
        return {"req": base_req, "observations": base_obs, "known_car": False, "age_s": 90}
    if first is c.FEED_STALE:
        return {"req": fix("S0", -1), "observations": [obs(-11, "S0")], "age_s": 90}
    if first is c.NOT_RUNNING:
        return {"req": fix("S0", -11), "observations": [obs(-11, "S0")]}
    if first is c.STALE_LOCATION:
        return {"req": fix("S0", -11), "observations": [obs(-1, "S2")]}
    if first is c.TOO_FAR:
        # Far from the train, and a prior accepted catch of another car on that same train.
        return {
            "req": fix("S0", -1),
            "observations": [obs(-1, "S2")],
            "priors": [prior(-6, "S2", car_label="1705")],
        }
    if first is c.SAME_TRAIN:
        return {
            "req": base_req,
            "observations": base_obs,
            "priors": [prior(-6, "S0", car_label="1705"), prior(-8, "S0", car_label="1704")],
        }
    if first is c.DUPLICATE:
        # Same car caught 1 min earlier at FAR: also an impossible 15 km jump.
        return {"req": base_req, "observations": base_obs, "priors": [prior(-2, "FAR", "1704")]}
    raise AssertionError(first)


ORDER = list(ReasonCode)
PAIRS = list(itertools.pairwise(ORDER))


@pytest.mark.parametrize("first,second", PAIRS, ids=[f"{a}>{b}" for a, b in PAIRS])
def test_first_failing_check_wins(first, second):
    case = _both(first)
    req, observations = case["req"], case["observations"]
    priors = case.get("priors", [])
    known_car, age_s = case.get("known_car", True), case.get("age_s", 0.0)
    assert reason(check(req, observations, priors, known_car=known_car, age_s=age_s)) == first


def test_second_code_of_each_pair_really_fails_on_its_own():
    """Guards the ordering test: removing the first failure must expose the second."""
    c = ReasonCode
    assert reason(check(*at_s0_now(), age_s=90)) == c.FEED_STALE
    assert reason(check(fix("S0", -1), [obs(-11, "S0")])) == c.NOT_RUNNING
    assert reason(check(fix("S0", -11), [obs(-11, "S0"), obs(-1, "S0")])) == c.STALE_LOCATION
    assert reason(check(fix("S0", -1), [obs(-1, "S2")])) == c.TOO_FAR
    same_train = [prior(-6, "S2", car_label="1705")]
    assert reason(check(fix("S2", -1), [obs(-1, "S2")], same_train)) == c.SAME_TRAIN
    assert reason(check(*at_s0_now(), [prior(-8, "S0", car_label="1704")])) == c.DUPLICATE
    teleport = [prior(-2, "FAR", "1705", vehicle="V2", trip="T2")]
    assert reason(check(*at_s0_now(), teleport)) == c.TOO_FAST


# --- boundaries -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "age_s,expected", [(T.FEED_MAX_AGE_S, "ACCEPTED"), (T.FEED_MAX_AGE_S + 0.1, "FEED_STALE")]
)
def test_feed_age_boundary(age_s, expected):
    assert reason(check(*at_s0_now(), age_s=age_s)) == expected


@pytest.mark.parametrize(
    "extra_s,expected", [(0, "ACCEPTED"), (1, "STALE_LOCATION")], ids=["exact", "plus_1s"]
)
def test_fix_age_boundary(extra_s, expected):
    t = -(T.FIX_MAX_AGE.total_seconds() + extra_s) / 60
    observations = [obs(t, "S0"), obs(-T.RUNNING_LOOKBACK.total_seconds() / 60, "S0")]
    assert reason(check(fix("S0", t), observations)) == expected


def _off_line_case(offset_m: float, accuracy_m: float = 20.0):
    """Fix 5 km north of S4 (no station rule possible); train offset_m east, no stop_id."""
    req = fix("S4", -1, accuracy_m=accuracy_m, offset_north_m=5000)
    lat, lon = point("S4", east_m=offset_m, north_m=5000)
    return req, [obs_at(-1, lat, lon)]


@pytest.mark.parametrize("delta,expected", [(-1, "ACCEPTED"), (1, "TOO_FAR")])
def test_distance_rule_boundary(delta, expected):
    radius = max(T.RADIUS_M, T.ACCURACY_MULT * 20.0)
    assert reason(check(*_off_line_case(radius + delta))) == expected


def test_accuracy_cannot_buy_unlimited_radius():
    cap = T.ACCURACY_MULT * T.RADIUS_M
    assert reason(check(*_off_line_case(cap - 1, accuracy_m=1000))) == "ACCEPTED"
    assert reason(check(*_off_line_case(cap + 1, accuracy_m=1000))) == "TOO_FAR"


@pytest.mark.parametrize(
    "extra_s,expected", [(0, "DUPLICATE"), (1, "ACCEPTED")], ids=["exact", "plus_1s"]
)
def test_duplicate_ride_window_boundary(extra_s, expected):
    req, o = fix("S0", 0), [obs(0, "S0")]
    t = -(T.RIDE_WINDOW.total_seconds() + extra_s) / 60
    assert reason(check(req, o, [prior(t, "S0", car_label="1704")])) == expected


# --- guards -----------------------------------------------------------------------------


def test_off_line_fix_does_not_use_station_rule():
    req = fix("S4", -1, offset_north_m=5000)
    v = check(req, [obs(-1, "S4")])
    assert reason(v) == "TOO_FAR"
    assert v.min_distance_m == pytest.approx(5000, abs=1)


def test_station_rule_compares_parent_ids():
    v = check(fix("S0", -1), [obs(-1, "S1", platform=1)])
    assert v.accepted
    assert v.station_id == "S1"


def _min_distance_case(code: str):
    req, o = at_s0_now()
    return {
        "UNKNOWN_CAR": lambda: check(req, o, known_car=False),
        "NOT_RUNNING": lambda: check(fix("S0", -1), [obs(-11, "S0")]),
        "STALE_LOCATION": lambda: check(fix("S0", -11), [obs(-1, "S2")]),
        "TOO_FAR": lambda: check(fix("S0", -1), [obs(-1, "S2")]),
        "SAME_TRAIN": lambda: check(req, o, [prior(-6, "S0", car_label="1705")]),
        "TOO_FAST": lambda: check(
            fix("FAR", -1),
            [obs(-1, "FAR", vehicle="V9", trip="T9", cars=("1704",))],
            [prior(-3, "S0", vehicle="V2", trip="T2")],
        ),
    }[code]()


@pytest.mark.parametrize("code", ["STALE_LOCATION", "TOO_FAR", "SAME_TRAIN", "TOO_FAST"])
def test_min_distance_recorded_on_rejects(code):
    v = _min_distance_case(code)
    assert reason(v) == code
    assert v.min_distance_m is not None


@pytest.mark.parametrize("code", ["UNKNOWN_CAR", "NOT_RUNNING"])
def test_min_distance_absent_before_running_check(code):
    v = _min_distance_case(code)
    assert reason(v) == code
    assert v.min_distance_m is None


def test_verify_is_pure():
    req, o = at_s0_now()
    priors = [prior(-25, "S3", car_label="1705"), prior(-30, "S0", car_label="1704")]
    before = copy.deepcopy(priors)
    feed = FakeFeed(list(o))  # now() raises: any clock read fails this test
    stations = FakeStations()
    first = verify(req, feed, stations, priors, True, NOW)
    assert feed.since_calls == [NOW - max(T.RUNNING_LOOKBACK, T.FIX_MAX_AGE + T.WINDOW_BEFORE_FIX)]
    assert feed.age_calls == 1
    assert feed.history_calls == 0
    second = verify(req, FakeFeed(list(o)), stations, priors, True, NOW)
    assert first == second
    assert first.accepted
    assert priors == before


def test_observations_after_now_are_ignored():
    # The only "nearby" sighting is timestamped in the future: it must not count.
    v = check(fix("S0", -1), [obs(-1, "S5"), obs(+1, "S0")])
    assert reason(v) == "TOO_FAR"


def test_scenarios_file_matches():
    rows = run(SCENARIOS)
    assert rows, "scenarios.json is empty"
    mismatches = [r for r in rows if r[1] != r[2]]
    assert mismatches == []
    codes = {expected for _, expected, _ in rows}
    assert {c.value for c in ReasonCode} | {"ACCEPTED"} == codes


def test_thresholds_window_covers_running_and_fix_age():
    # The single fetch must reach back far enough for both checks.
    reach = max(T.RUNNING_LOOKBACK, T.FIX_MAX_AGE + T.WINDOW_BEFORE_FIX)
    assert reach >= T.RUNNING_LOOKBACK
    assert reach >= T.FIX_MAX_AGE + T.WINDOW_BEFORE_FIX
    assert reach == timedelta(minutes=13)


# --- B8: station_context ---------------------------------------------------------------------

def _ctx(req, nearby):
    return station_context(req, FakeStations(), nearby, NOW)


def test_b8_train_stopped_at_players_station():
    assert _ctx(fix("S3", -1), [obs(-2, "S3")]) == StationContext("S3", True)


def test_b8_no_train_in_window():
    # 10 min before the fix: outside [fix_ts - WINDOW_BEFORE_FIX, now].
    assert _ctx(fix("S3", -1), [obs(-11, "S3")]) == StationContext("S3", False)


def test_b8_incoming_at_neighbor_counts():
    nearby = [obs(-2, "S4", platform=2, status="INCOMING_AT")]
    assert _ctx(fix("S3", -1), nearby) == StationContext("S3", True)


def test_b8_in_transit_does_not_count():
    nearby = [obs(-2, "S3", status="IN_TRANSIT_TO")]
    assert _ctx(fix("S3", -1), nearby) == StationContext("S3", False)


def test_b8_off_line_fix_never_sees_train_here():
    req = fix("S3", -1, offset_north_m=5000)
    assert haversine_m(req.lat, req.lon, STATIONS["S3"].lat, STATIONS["S3"].lon) > _radius(req)
    assert _ctx(req, [obs(-2, "S3")]) == StationContext("S3", False)


@pytest.mark.parametrize("t_min", [-11, +2])
def test_b8_invalid_fix_has_no_context(t_min):
    assert _ctx(fix("S3", t_min), [obs(-2, "S3")]) is None


@pytest.mark.parametrize("accuracy_m", [10.0, 300.0, 1000.0])
def test_radius_helper_matches_verify(accuracy_m):
    # verify()'s body is frozen by B8, so _radius() repeats its formula. Prove they agree: far
    # from every station, verify() accepts a train just inside _radius() and rejects just outside.
    base = point("S5", north_m=-50_000)
    for delta, accepted in [(-1.0, True), (+1.0, False)]:
        req = fix(base, -1, accuracy_m=accuracy_m)
        lat, lon = point(base, north_m=_radius(req) + delta)
        v = verify(req, FakeFeed([obs_at(-1, lat, lon)]), FakeStations(), [], True, NOW)
        assert v.accepted is accepted, (accuracy_m, delta, v.reason)


# --- B9: player_station ------------------------------------------------------------------------


def test_b9_player_at_station_within_radius():
    assert player_station(fix("S0", -1), FakeStations(), "red") == "S0"


def test_b9_fix_far_from_any_station():
    assert player_station(fix("S0", -1, offset_north_m=2000), FakeStations(), "red") is None


class OrangeOnlyStations(FakeStations):
    """FakeStations whose stations serve only the Orange line."""

    def nearest(self, lat, lon):
        s = super().nearest(lat, lon)
        return Station(s.stop_id, s.name, s.lat, s.lon, frozenset({Line.ORANGE}))


def test_b9_nearest_station_on_another_line():
    req = fix("S0", -1)
    assert player_station(req, OrangeOnlyStations(), "red") is None
    assert player_station(req, OrangeOnlyStations(), "orange") == "S0"


@pytest.mark.parametrize("accuracy_m,expected", [(400.0, "S0"), (20.0, None)])
def test_b9_accuracy_widens_radius_up_to_cap(accuracy_m, expected):
    req = fix("S0", -1, accuracy_m=accuracy_m, offset_north_m=600)  # radius 800 vs 400
    assert player_station(req, FakeStations(), "red") == expected


def test_b9_no_line_no_player_station():
    assert player_station(fix("S0", -1), FakeStations(), None) is None
