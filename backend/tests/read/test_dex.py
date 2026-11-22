"""GET /dex?line=. Expected values are literals from the table in tests/fixtures/seed/seed.py."""

from __future__ import annotations

import pytest

from tests.read.conftest import auth_headers, example

DEX_EXAMPLE = example("dex_red.json")
DEX_KEYS = set(DEX_EXAMPLE)
# last_ridden_at is optional (added for C11). dex_red.json stays unchanged on purpose, so the
# key is added here until the contract's variants/dex_red_with_last_ridden.json lands.
ROW_KEYS = set(DEX_EXAMPLE["cars"][0]) | {"last_ridden_at"}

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
    # last_ridden_at is checked by test_last_ridden_at.
    rows = [{k: v for k, v in c.items() if k != "last_ridden_at"} for c in body["cars"]]
    assert rows == expected


def test_last_ridden_at(client, users):
    # seed.py: alice caught 1704 twice, A1 2026-11-23T04:00:00Z then A3 2026-11-25T08:05:00Z.
    alice = {c["label"]: c for c in get_dex(client, users["alice"], "red")["cars"]}
    assert alice["1704"]["last_ridden_at"] == "2026-11-25T08:05:00Z"  # latest, not first
    assert alice["1501"]["last_ridden_at"] == "2026-11-23T08:10:00Z"  # A2, single catch
    assert alice["1705"]["last_ridden_at"] is None  # uncaught
    # carol's only catch of 1812 (C3) was rejected: still uncaught, so null.
    carol = {c["label"]: c for c in get_dex(client, users["carol"], "red")["cars"]}
    assert carol["1812"]["caught"] is False
    assert carol["1812"]["last_ridden_at"] is None


def test_line_with_no_cars_is_empty(client, users):
    body = get_dex(client, users["alice"], "blue")
    assert (body["line"], body["total_count"], body["caught_count"], body["cars"]) == (
        "blue",
        0,
        0,
        [],
    )
