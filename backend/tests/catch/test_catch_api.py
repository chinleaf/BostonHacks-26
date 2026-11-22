"""POST /catch end to end against the test DB, with B3's fakes for the feed and stations."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta

import httpx
import pytest

from app.auth.router import CONTRACT_DIR
from app.catch.router import stations_dep
from app.core import db as core_db
from app.core.types import COINS, Line, Station, Tier
from app.main import app
from tests.auth.conftest import _loop_factory
from tests.catch.conftest import auth, payload
from tests.catch.fakes import NOW, STATIONS, FakeStations, obs, obs_at, point

EXAMPLES = CONTRACT_DIR / "examples"
RARE = COINS[Tier.RARE]  # conftest seeds 1704 and 1705 as rare (B5: coins by tier)
RARE_LEDGER = [("catch", RARE), ("discovery", 2 * RARE)]
ACCEPTED_KEYS = list(json.loads((EXAMPLES / "catch_accepted.json").read_text(encoding="utf-8")))
TOO_FAR_KEYS = list(
    json.loads((EXAMPLES / "catch_rejected_TOO_FAR.json").read_text(encoding="utf-8"))
)
# B8: TOO_FAR rejects now carry E1's optional fields, in the variant's key order.
TOO_FAR_CONTEXT_KEYS = list(
    json.loads(
        (EXAMPLES / "variants" / "catch_rejected_TOO_FAR_train_here.json").read_text(
            encoding="utf-8"
        )
    )
)


def post(client, token, body):
    return client.post("/catch", json=body, headers=auth(token))


def ledger(db) -> list[tuple[str, int]]:
    return db.conn.execute("select source, delta from coin_ledger order by id").fetchall()


# 1 ---------------------------------------------------------------------------------------
def test_idempotent_replay_returns_identical_body_and_writes_nothing(client, db):
    body = payload()
    first = post(client, db.token, body)
    second = post(client, db.token, body)
    assert first.status_code == second.status_code == 200
    assert first.content == second.content
    assert first.json()["verdict"] == "accepted"
    assert list(first.json()) == ACCEPTED_KEYS
    assert db.count("catches") == 1
    assert ledger(db) == RARE_LEDGER


# 2 ---------------------------------------------------------------------------------------
def test_reject_is_stored_and_unpaid(client, db):
    r = post(client, db.token, payload(station="S2"))  # 2 km from the train at S0
    assert r.status_code == 200
    body = r.json()
    assert body["reason"] == "TOO_FAR"
    assert list(body) == TOO_FAR_CONTEXT_KEYS  # B8 appends the two context fields
    assert "min_distance_m" not in body
    assert (body["line"], body["tier"], body["station_id"], body["station_name"]) == (None,) * 4
    assert (body["coins_awarded"], body["is_discovery"]) == (0, False)
    row = db.conn.execute("select verdict, reason, min_distance_m from catches").fetchall()
    assert len(row) == 1
    assert row[0][:2] == ("rejected", "TOO_FAR")
    assert row[0][2] is not None and abs(row[0][2] - 2000) < 1
    assert db.count("coin_ledger") == 0


# 3 ---------------------------------------------------------------------------------------
def test_first_catch_is_a_discovery(client, db):
    body = post(client, db.token, payload()).json()
    assert body["verdict"] == "accepted"
    assert (body["coins_awarded"], body["is_discovery"]) == (3 * RARE, True)
    assert (body["line"], body["tier"], body["tier_provisional"]) == ("red", "rare", True)
    assert (body["station_id"], body["station_name"]) == ("S0", "Station 0")
    assert ledger(db) == RARE_LEDGER


# 4 ---------------------------------------------------------------------------------------
def test_second_catch_of_same_car_is_not_a_discovery(client, db, feed):
    assert post(client, db.token, payload()).json()["is_discovery"] is True
    # 25 min later: past RIDE_WINDOW, so not a DUPLICATE. Same train back at S0.
    feed.clock = NOW + timedelta(minutes=25)
    feed.observations = [obs(24, "S0")]
    before = db.count("coin_ledger")
    body = post(client, db.token, payload(t_min=24)).json()
    assert body["verdict"] == "accepted", body
    assert (body["is_discovery"], body["coins_awarded"]) == (False, RARE)
    assert db.count("coin_ledger") == before + 1


# 5 ---------------------------------------------------------------------------------------
def test_concurrent_same_key_stores_once(db, overrides):
    body = payload()

    async def race():
        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
                return await asyncio.gather(
                    c.post("/catch", json=body, headers=auth(db.token)),
                    c.post("/catch", json=body, headers=auth(db.token)),
                )
        finally:
            await core_db.close()  # the pool belongs to this loop

    with asyncio.Runner(loop_factory=_loop_factory) as runner:
        a, b = runner.run(race())
    assert a.status_code == b.status_code == 200
    assert a.content == b.content
    assert db.count("catches") == 1
    assert ledger(db) == RARE_LEDGER


# 6 ---------------------------------------------------------------------------------------
def test_feed_stale_is_503_and_stores_nothing(client, db, feed):
    feed.age_s = 90
    r = post(client, db.token, payload())
    assert r.status_code == 503
    assert r.content == (EXAMPLES / "catch_rejected_FEED_STALE.json").read_bytes()
    assert db.count("catches") == 0
    assert db.count("coin_ledger") == 0


# 7 ---------------------------------------------------------------------------------------
def test_one_clock_server_ts_and_ledger_ts_come_from_the_feed(client, db):
    body = post(client, db.token, payload()).json()
    assert body["server_ts"] == NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
    (server_ts,) = db.conn.execute("select server_ts from catches").fetchone()
    assert server_ts == NOW
    ts = [r[0] for r in db.conn.execute("select ts from coin_ledger").fetchall()]
    assert ts == [NOW, NOW]


# 8 ---------------------------------------------------------------------------------------
def test_key_reused_by_another_user_is_422(client, db):
    body = payload()
    assert post(client, db.token, body).status_code == 200
    counts = (db.count("catches"), db.count("coin_ledger"))
    _, other_token = db.add_user("other")
    r = post(client, other_token, body)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert (db.count("catches"), db.count("coin_ledger")) == counts


# 9 ---------------------------------------------------------------------------------------
def test_replay_flag_comes_from_the_feed(client, db, feed):
    feed.replay = True
    assert post(client, db.token, payload()).json()["replay"] is True


# 10 --------------------------------------------------------------------------------------
def test_no_token_is_401(client, db):
    r = client.post("/catch", json=payload())
    assert r.status_code == 401
    assert r.content == (EXAMPLES / "error.json").read_bytes()
    assert db.count("catches") == 0


def test_payload_helper_keys_are_fresh():
    assert payload()["idempotency_key"] != payload()["idempotency_key"]
    uuid.UUID(payload()["idempotency_key"])


# --- B8: station context on catch responses ------------------------------------------------

B8_VEHICLE = "V-B8"
CONTEXT_FIELDS = ("nearest_station_id", "train_here")


@pytest.fixture
def b8(db):
    """Platform rows for S0..S4 (parents S3, S4 added) and a helper to insert observations."""
    for sid in ("S3", "S4"):
        s = STATIONS[sid]
        db.conn.execute(
            "insert into stations (stop_id, parent_stop_id, line, name, lat, lon)"
            " values (%s, null, 'red', %s, %s, %s)",
            (sid, s.name, s.lat, s.lon),
        )
    for i in range(5):
        s = STATIONS[f"S{i}"]
        for p in (1, 2):
            db.conn.execute(
                "insert into stations (stop_id, parent_stop_id, line, name, lat, lon)"
                " values (%s, %s, 'red', %s, %s, %s)",
                (f"S{i}-p{p}", f"S{i}", s.name, s.lat, s.lon),
            )
    db.conn.execute("delete from car_observations where vehicle_id = %s", (B8_VEHICLE,))

    def add_obs(t_min: float, station: str, status: str = "STOPPED_AT", car: str = "1901"):
        s = STATIONS[station]
        db.conn.execute(
            "insert into car_observations (ts, car_label, vehicle_id, trip_id, route_id,"
            " stop_id, current_status, lat, lon)"
            " values (%s, %s, %s, 'T-B8', 'Red', %s, %s, %s, %s)",
            (NOW + timedelta(minutes=t_min), car, B8_VEHICLE, f"{station}-p1", status,
             s.lat, s.lon),
        )

    yield add_obs
    db.conn.execute("delete from car_observations where vehicle_id = %s", (B8_VEHICLE,))


def stored_context(db, catch_id):
    return db.conn.execute(
        "select nearest_station_id, train_here from catches where id = %s", (catch_id,)
    ).fetchone()


# 8 -----------------------------------------------------------------------------------------
def test_b8_unknown_car_with_train_stopped_here(client, db, b8):
    b8(-2, "S3")  # STOPPED_AT S3-p1, 1 min before the fix
    body = post(client, db.token, payload(station="S3", car_label="0000")).json()
    assert body["reason"] == "UNKNOWN_CAR"
    assert list(body) == TOO_FAR_CONTEXT_KEYS  # E1's order: fields appended after replay
    assert (body["nearest_station_id"], body["train_here"]) == ("S3", True)
    assert stored_context(db, body["catch_id"]) == ("S3", True)


# 9 -----------------------------------------------------------------------------------------
def test_b8_unknown_car_no_train_in_window(client, db, b8):
    b8(-20, "S3")  # long before fix_ts - WINDOW_BEFORE_FIX
    body = post(client, db.token, payload(station="S3", car_label="0000")).json()
    got = (body["reason"], body["nearest_station_id"], body["train_here"])
    assert got == ("UNKNOWN_CAR", "S3", False)
    assert stored_context(db, body["catch_id"]) == ("S3", False)


# 10 ----------------------------------------------------------------------------------------
def test_b8_too_far_carries_context(client, db, b8):
    body = post(client, db.token, payload(station="S2")).json()  # the feed's train is at S0
    assert body["reason"] == "TOO_FAR"
    assert (body["nearest_station_id"], body["train_here"]) == ("S2", False)


def test_b8_not_running_carries_context(client, db, feed, b8):
    feed.observations = []  # 1704 not seen within RUNNING_LOOKBACK
    b8(-2, "S0", car="1999")  # some other train stopped at S0
    body = post(client, db.token, payload(station="S0")).json()
    assert body["reason"] == "NOT_RUNNING"
    assert (body["nearest_station_id"], body["train_here"]) == ("S0", True)


# 11 ----------------------------------------------------------------------------------------
def _no_context(body, reason):
    assert body["reason"] == reason
    assert not any(k in body for k in CONTEXT_FIELDS), body
    assert list(body) == TOO_FAR_KEYS  # the plain catch shape


def test_b8_other_reasons_omit_context(client, db, feed, b8):
    b8(-2, "S0")  # a train here, so a context, if computed, would be non-null
    _no_context(post(client, db.token, payload(t_min=-11)).json(), "STALE_LOCATION")

    assert post(client, db.token, payload()).json()["verdict"] == "accepted"  # 1704, V1/T1
    _no_context(post(client, db.token, payload(car_label="1705")).json(), "SAME_TRAIN")
    _no_context(post(client, db.token, payload()).json(), "DUPLICATE")

    db.conn.execute(
        "insert into cars (label, line, series, first_seen, tier)"
        " values ('1800', 'red', '18', %s, 'rare')",
        (NOW - timedelta(days=30),),
    )
    feed.observations.append(obs(-1, "S5", vehicle="V2", trip="T2", cars=("1800",)))
    # 5 km from the accepted 1704 fix, 30 s later: far over MAX_SPEED_MPS.
    fast = payload(station="S5", t_min=-0.5, car_label="1800")
    _no_context(post(client, db.token, fast).json(), "TOO_FAST")

    rows = db.conn.execute(
        "select nearest_station_id, train_here from catches where verdict = 'rejected'"
    ).fetchall()
    assert len(rows) == 4 and all(r == (None, None) for r in rows)


# 12 ----------------------------------------------------------------------------------------
def test_b8_accepted_has_station_id_and_no_context(client, db, b8):
    body = post(client, db.token, payload()).json()
    assert body["verdict"] == "accepted"
    assert body["station_id"] == "S0"
    assert not any(k in body for k in CONTEXT_FIELDS)
    assert list(body) == ACCEPTED_KEYS


# 13 ----------------------------------------------------------------------------------------
def test_b8_retry_is_byte_identical_after_observations_vanish(client, db, b8):
    b8(-2, "S3")
    body = payload(station="S3", car_label="0000")
    first = post(client, db.token, body)
    assert first.json()["train_here"] is True
    db.conn.execute("delete from car_observations where vehicle_id = %s", (B8_VEHICLE,))
    second = post(client, db.token, body)
    assert second.content == first.content
    assert db.count("catches") == 1


# 14 ----------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "variant", ["catch_rejected_TOO_FAR_train_here", "catch_rejected_TOO_FAR_no_train"]
)
def test_b8_too_far_shape_matches_variant(client, db, b8, variant):
    want = json.loads((EXAMPLES / "variants" / f"{variant}.json").read_text(encoding="utf-8"))
    body = post(client, db.token, payload(station="S2")).json()
    assert list(body) == list(want)
    got_types = {k: type(body[k]) for k in CONTEXT_FIELDS}
    assert got_types == {k: type(want[k]) for k in CONTEXT_FIELDS}


# --- B9: accepted catches show the player's nearest station ---------------------------------


def stored_stations(db, catch_id):
    return db.conn.execute(
        "select station_id, matched_station_id from catches where id = %s", (catch_id,)
    ).fetchone()


# 6 -----------------------------------------------------------------------------------------
def test_b9_station_rule_accept_shows_players_station(client, db, feed):
    feed.observations = [obs(-1, "S1")]  # train at the next stop, 1 km away
    body = post(client, db.token, payload(station="S0")).json()
    assert body["verdict"] == "accepted"
    assert (body["station_id"], body["station_name"]) == ("S0", "Station 0")
    assert stored_stations(db, body["catch_id"]) == ("S0", "S1")


# 7 -----------------------------------------------------------------------------------------
def test_b9_distance_accept_off_station_keeps_matched(client, db, feed):
    lat, lon = point("S0", north_m=2000)  # 2 km from every station
    tlat, tlon = point("S0", north_m=2100)  # train 100 m away, no stop_id
    feed.observations = [obs_at(-1, tlat, tlon)]
    req = payload(station="S0")
    req.update(lat=lat, lon=lon)
    body = post(client, db.token, req).json()
    assert body["verdict"] == "accepted"
    sid, matched = stored_stations(db, body["catch_id"])
    assert body["station_id"] == sid == matched  # no player station: same as before B9


# 8 -----------------------------------------------------------------------------------------
def test_b9_players_station_on_another_line_keeps_matched(client, db, feed):
    db.conn.execute(
        "insert into cars (label, line, series, first_seen, tier)"
        " values ('1800', 'orange', '18', %s, 'rare')",
        (NOW - timedelta(days=30),),
    )
    feed.observations = [obs(-1, "S1", cars=("1800",))]
    body = post(client, db.token, payload(station="S0", car_label="1800")).json()
    assert body["verdict"] == "accepted"
    assert body["station_id"] == "S1"  # S0 serves red only; the car is orange
    assert stored_stations(db, body["catch_id"]) == ("S1", "S1")


# 9 -----------------------------------------------------------------------------------------
class _ElsewhereStations(FakeStations):
    """Every station serves Orange only, so no red car would get a player station now."""

    def nearest(self, lat, lon):
        s = super().nearest(lat, lon)
        return Station(s.stop_id, s.name, s.lat, s.lon, frozenset({Line.ORANGE}))


def test_b9_retry_is_byte_identical_and_not_recomputed(client, db, feed):
    feed.observations = [obs(-1, "S1")]
    body = payload(station="S0")
    first = post(client, db.token, body)
    assert first.json()["station_id"] == "S0"
    assert post(client, db.token, body).content == first.content
    # Recomputing now would give no player station (S1, the matched one): the stored S0 wins.
    app.dependency_overrides[stations_dep] = _ElsewhereStations
    assert post(client, db.token, body).content == first.content
    assert db.count("catches") == 1


# 10 ----------------------------------------------------------------------------------------
def test_b9_rejects_store_no_matched_station(client, db, feed):
    too_far = post(client, db.token, payload(station="S2")).json()
    assert too_far["reason"] == "TOO_FAR"
    assert stored_stations(db, too_far["catch_id"]) == (None, None)
    assert post(client, db.token, payload()).json()["verdict"] == "accepted"
    same_train = post(client, db.token, payload(car_label="1705")).json()
    assert same_train["reason"] == "SAME_TRAIN"
    # station_id on this reject is verify()'s matched station, stored as before B9.
    assert stored_stations(db, same_train["catch_id"]) == ("S0", None)
