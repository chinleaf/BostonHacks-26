"""GET /dex?line=. Expected values are literals from the table in tests/fixtures/seed/seed.py."""

from __future__ import annotations

import pytest

from tests.read.conftest import auth_headers, example

DEX_EXAMPLE = example("dex_red.json")
DEX_KEYS = set(DEX_EXAMPLE)
ROW_KEYS = set(DEX_EXAMPLE["cars"][0])

# label, series, tier, tier_provisional, sorted by series then label
RED = [
    ("1501", "15", "common", False),
    ("1502", "15", "uncommon", False),
    ("1704", "17", "rare", True),
    ("1705", "17", "common", True),
    ("1812", "18", "epic", False),
    ("1901", "19", None, True),
]
ORANGE = [
    ("1201", "12", "common", False),
    ("1202", "12", "uncommon", True),
    ("1403", "14", "rare", False),
    ("1404", "14", "common", True),
    ("1410", "14", "epic", False),
    ("1411", "14", "legendary", True),
]
LINES = {"red": RED, "orange": ORANGE}

# (handle, line): {label: times_ridden} for caught cars; every other car is uncaught.
CAUGHT = {
    ("alice", "red"): {"1501": 1, "1704": 2},
    ("bob", "red"): {},
    ("carol", "red"): {"1502": 1, "1705": 1, "1901": 1},  # 1812: rejected only, NOT caught
    ("alice", "orange"): {"1201": 1},
    ("bob", "orange"): {"1202": 1, "1403": 2, "1404": 1},
    ("carol", "orange"): {},
}


def get_dex(client, user_id, line):
    r = client.get(f"/dex?line={line}", headers=auth_headers(user_id))
    assert r.status_code == 200, r.text
    return r.json()


def test_shape_matches_contract(client, users):
    body = get_dex(client, users["alice"], "red")
    assert set(body) == DEX_KEYS
    for row in body["cars"]:
        assert set(row) == ROW_KEYS


@pytest.mark.parametrize("line", ["red", "orange"])
def test_line_contents_sorted(client, users, line):
    body = get_dex(client, users["alice"], line)
    assert body["line"] == line
    assert [c["label"] for c in body["cars"]] == [c[0] for c in LINES[line]]
    assert body["total_count"] == 6


@pytest.mark.parametrize("line", ["red", "orange"])
@pytest.mark.parametrize("handle", ["alice", "bob", "carol"])
def test_caught_flags(client, users, handle, line):
    body = get_dex(client, users[handle], line)
    caught = CAUGHT[(handle, line)]
    assert body["caught_count"] == len(caught)
    expected = [
        {
            "label": label,
            "series": series,
            "tier": tier,  # uncaught rows still carry their tier
            "tier_provisional": provisional,
            "caught": label in caught,
            "times_ridden": caught.get(label),  # None (no ride stats) when uncaught
        }
        for label, series, tier, provisional in LINES[line]
    ]
    assert body["cars"] == expected


def test_line_with_no_cars_is_empty(client, users):
    body = get_dex(client, users["alice"], "blue")
    assert (body["line"], body["total_count"], body["caught_count"], body["cars"]) == (
        "blue",
        0,
        0,
        [],
    )
