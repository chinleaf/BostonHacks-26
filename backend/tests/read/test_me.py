"""GET /me. Expected values are literals from the table in tests/fixtures/seed/seed.py."""

from __future__ import annotations

import pytest

from tests.read.conftest import auth_headers, example

ME_KEYS = set(example("me.json"))

# handle: (coins, cars_discovered, times_ridden)
EXPECTED = {
    "alice": (250, 3, 4),
    "bob": (250, 3, 4),
    "carol": (120, 3, 3),
}

# handle: (rank_day, rank_week, rank_all), coins metric
EXPECTED_RANKS = {
    "alice": (1, 2, 2),
    "bob": (3, 1, 1),
    "carol": (2, 3, 3),
}


def get_me(client, user_id):
    r = client.get("/me", headers=auth_headers(user_id))
    assert r.status_code == 200, r.text
    return r.json()


def test_shape_matches_contract(client, users):
    assert set(get_me(client, users["alice"])) == ME_KEYS


@pytest.mark.parametrize("handle", ["alice", "bob", "carol"])
def test_per_user_values(client, users, handle):
    body = get_me(client, users[handle])
    assert body["user_id"] == users[handle]
    assert body["handle"] == handle
    assert (body["coins"], body["cars_discovered"], body["times_ridden"]) == EXPECTED[handle]


def test_rejected_catch_excluded(client, users):
    # carol's only catch of 1812 is rejected (TOO_FAR): it is neither a discovery nor a ride.
    # Dropping verdict = 'accepted' gives 4 and 4.
    body = get_me(client, users["carol"])
    assert body["cars_discovered"] == 3
    assert body["times_ridden"] == 3


def test_coins_equal_ledger_sum(client, users):
    # The ledger, not catches x tier: carol's reject has a catches row but no ledger row,
    # alice's 1501 paid as 'uncommon' though cars.tier is now 'common' (catches x current
    # tier gives alice 220), and carol's 1901 has a null tier but paid Common.
    assert get_me(client, users["alice"])["coins"] == 250
    assert get_me(client, users["carol"])["coins"] == 120


@pytest.mark.xfail(strict=True, reason="D3")  # ranks may be null until D3 (contract)
@pytest.mark.parametrize("handle", ["alice", "bob", "carol"])
def test_ranks(client, users, handle):
    body = get_me(client, users[handle])
    assert (body["rank_day"], body["rank_week"], body["rank_all"]) == EXPECTED_RANKS[handle]


def test_no_token_is_401(client):
    r = client.get("/me")
    assert r.status_code == 401
    assert r.json() == example("error.json")
