"""GET /me/stations (C8). Uses D's read fixtures (tests/read/conftest.py) and seed.

Expected rows are literals worked out by hand from the catch table in
tests/fixtures/seed/seed.py (accepted catches only, station_id not null):

  alice  place-state  1 catch  1 car   2026-11-25T13:00:00Z   (A4)
         place-sstat  1        1       2026-11-25T08:05:00Z   (A3)
         place-dwnxg  1        1       2026-11-23T08:10:00Z   (A2)
         place-pktrm  1        1       2026-11-23T04:00:00Z   (A1)
  bob    place-dwnxg  3        3       2026-11-25T12:45:00Z   (B0, B2, B3: 1404, 1202, 1403)
         place-state  1        1       2026-11-24T17:00:00Z   (B1)
  carol  place-pktrm  2        2       2026-11-25T12:30:00Z   (C1, C4)
         place-sstat  1        1       2026-11-24T23:00:00Z   (C2)
         (C3 is rejected with no station: absent)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from tests.read.conftest import auth_headers, example

ROW_KEYS = set(example("me_stations.json")["stations"][0])

EXPECTED = {
    "alice": [
        ("place-state", 1, 1, "2026-11-25T13:00:00Z"),
        ("place-sstat", 1, 1, "2026-11-25T08:05:00Z"),
        ("place-dwnxg", 1, 1, "2026-11-23T08:10:00Z"),
        ("place-pktrm", 1, 1, "2026-11-23T04:00:00Z"),
    ],
    "bob": [
        ("place-dwnxg", 3, 3, "2026-11-25T12:45:00Z"),
        ("place-state", 1, 1, "2026-11-24T17:00:00Z"),
    ],
    "carol": [
        ("place-pktrm", 2, 2, "2026-11-25T12:30:00Z"),
        ("place-sstat", 1, 1, "2026-11-24T23:00:00Z"),
    ],
}

INSERT = """
insert into catches (user_id, car_label, idempotency_key, lat, lon, accuracy_m, fix_ts,
                     server_ts, verdict, reason, station_id, tier_at_catch, is_discovery)
values (%s, %s, %s, 42.3555, -71.0602, 20, %s, %s, %s, %s, %s, %s, false)
"""


def at(hour, minute=0):
    return datetime(2026, 11, 25, hour, minute, tzinfo=UTC)


def add_catch(conn, user_id, label, ts, station_id, reason=None):
    verdict = "accepted" if reason is None else "rejected"
    tier = "common" if reason is None else None
    conn.execute(INSERT, (user_id, label, uuid.uuid4(), ts, ts, verdict, reason, station_id, tier))


def rows(client, user_id):
    r = client.get("/me/stations", headers=auth_headers(user_id))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"stations"}
    return body["stations"]


def as_tuples(stations):
    return [
        (s["station_id"], s["catches"], s["cars_discovered"], s["last_catch_at"]) for s in stations
    ]


def test_shape_matches_contract(client, users):
    for row in rows(client, users["alice"]):
        assert set(row) == ROW_KEYS


@pytest.mark.parametrize("handle", ["alice", "bob", "carol"])
def test_per_user_rows(client, users, handle):
    assert as_tuples(rows(client, users[handle])) == EXPECTED[handle]


def test_rejected_catches_not_counted(client, users, db):
    # Two rejects at bob's busiest station, one with a car he never caught, both later than
    # anything accepted. Dropping verdict = 'accepted' gives (5, 4, 2026-11-25T14:30:00Z).
    conn, _ = db
    add_catch(conn, users["bob"], "1812", at(14), "place-dwnxg", reason="TOO_FAR")
    add_catch(conn, users["bob"], "1403", at(14, 30), "place-dwnxg", reason="DUPLICATE")
    # A reject at a station bob has no accepted catch at: no row at all.
    add_catch(conn, users["bob"], "1501", at(14, 40), "place-pktrm", reason="TOO_FAR")
    assert as_tuples(rows(client, users["bob"])) == EXPECTED["bob"]


def test_other_users_never_appear(client, users):
    # carol has 2 accepted catches at place-pktrm and bob 3 at place-dwnxg; alice has 1 at
    # each. Dropping the user filter merges everyone's rows into alice's.
    alice = {s["station_id"]: s for s in rows(client, users["alice"])}
    assert set(alice) == {"place-state", "place-sstat", "place-dwnxg", "place-pktrm"}
    assert alice["place-pktrm"]["catches"] == 1
    assert alice["place-dwnxg"]["catches"] == 1


def test_null_station_ignored(client, users, db):
    conn, _ = db
    add_catch(conn, users["carol"], "1410", at(14), None)
    assert as_tuples(rows(client, users["carol"])) == EXPECTED["carol"]


def test_no_catches_is_empty_list(client, db):
    conn, _ = db
    uid = conn.execute(
        "insert into users (handle, auth_sub) values ('nobody', 'dev:nobody') returning id"
    ).fetchone()[0]
    assert rows(client, uid) == []


def test_no_token_is_401(client):
    r = client.get("/me/stations")
    assert r.status_code == 401
    assert r.json() == example("error.json")


def test_bad_token_is_401(client):
    r = client.get("/me/stations", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401
