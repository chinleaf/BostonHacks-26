"""GET /cars/{label}. Expected values are literals from the table in tests/fixtures/seed/seed.py."""

from __future__ import annotations

import pytest

from tests.read.conftest import auth_headers, example

CAR_KEYS = set(example("car_detail.json"))
FIRST_CATCH_KEYS = set(example("car_detail.json")["first_catch"])

EXPECTED = {
    ("alice", "1704"): {
        "label": "1704",
        "line": "red",
        "series": "17",
        "tier": "rare",
        "tier_provisional": True,
        "caught": True,
        "times_ridden": 2,
        "first_catch": {
            "station_id": "place-pktrm",
            "station_name": "Park Street",
            "server_ts": "2026-11-23T04:00:00Z",
        },
    },
    # Current tier 'common' (it was 'uncommon' at catch time). Downtown Crossing has two
    # stations rows (red, orange): a careless join returns two first catches.
    ("alice", "1501"): {
        "label": "1501",
        "line": "red",
        "series": "15",
        "tier": "common",
        "tier_provisional": False,
        "caught": True,
        "times_ridden": 1,
        "first_catch": {
            "station_id": "place-dwnxg",
            "station_name": "Downtown Crossing",
            "server_ts": "2026-11-23T08:10:00Z",
        },
    },
    ("bob", "1403"): {
        "label": "1403",
        "line": "orange",
        "series": "14",
        "tier": "rare",
        "tier_provisional": False,
        "caught": True,
        "times_ridden": 2,
        "first_catch": {
            "station_id": "place-state",
            "station_name": "State",
            "server_ts": "2026-11-24T17:00:00Z",
        },
    },
    # Rejected-only: not caught.
    ("carol", "1812"): {
        "label": "1812",
        "line": "red",
        "series": "18",
        "tier": "epic",
        "tier_provisional": False,
        "caught": False,
        "times_ridden": None,
        "first_catch": None,
    },
    # Someone else caught it, this user didn't.
    ("bob", "1704"): {
        "label": "1704",
        "line": "red",
        "series": "17",
        "tier": "rare",
        "tier_provisional": True,
        "caught": False,
        "times_ridden": None,
        "first_catch": None,
    },
    # Null tier (unranked).
    ("carol", "1901"): {
        "label": "1901",
        "line": "red",
        "series": "19",
        "tier": None,
        "tier_provisional": True,
        "caught": True,
        "times_ridden": 1,
        "first_catch": {
            "station_id": "place-sstat",
            "station_name": "South Station",
            "server_ts": "2026-11-24T23:00:00Z",
        },
    },
}


def test_shape_matches_contract(client, users):
    r = client.get("/cars/1704", headers=auth_headers(users["alice"]))
    assert r.status_code == 200, r.text
    assert set(r.json()) == CAR_KEYS
    assert set(r.json()["first_catch"]) == FIRST_CATCH_KEYS


@pytest.mark.parametrize("handle,label", list(EXPECTED))
def test_known_label(client, users, handle, label):
    r = client.get(f"/cars/{label}", headers=auth_headers(users[handle]))
    assert r.status_code == 200, r.text
    assert r.json() == EXPECTED[(handle, label)]


@pytest.mark.parametrize("label", ["9999", "0001"])
def test_unknown_label_is_404(client, users, label):
    r = client.get(f"/cars/{label}", headers=auth_headers(users["alice"]))
    assert r.status_code == 404
    body = r.json()
    assert list(body) == ["error"]
    assert set(body["error"]) == {"code", "message"}
    assert body == example("error_not_found.json")


def test_no_token_is_401(client):
    assert client.get("/cars/1704").status_code == 401
