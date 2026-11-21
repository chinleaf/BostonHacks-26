"""GET /leaderboard. Expected values are literals from the table in tests/fixtures/seed/seed.py.

Ordering: score desc, then the earliest time the user reached that score, then user id.
Users with score 0 are unranked (contract: me.rank is null at 0), so they are not in entries.
"""

from __future__ import annotations

import pytest

from tests.fixtures.seed.seed import add_filler_users
from tests.read.conftest import EARLIER_NOW, auth_headers, example

LB = example("leaderboard_day_coins.json")
LB_KEYS = set(LB)
ENTRY_KEYS = set(LB["entries"][0])
ME_KEYS = set(LB["me"])

WINDOW_START = {
    "day": "2026-11-25T08:00:00Z",
    "week": "2026-11-23T08:00:00Z",
    "all": None,
}

# (window, metric): [(handle, score)] in rank order 1, 2, 3
EXPECTED = {
    ("all", "coins"): [("bob", 250), ("alice", 250), ("carol", 120)],
    ("week", "coins"): [("bob", 220), ("alice", 130), ("carol", 90)],
    ("day", "coins"): [("alice", 70), ("carol", 60), ("bob", 40)],
    ("all", "cars"): [("bob", 3), ("carol", 3), ("alice", 3)],
    ("week", "cars"): [("alice", 3), ("bob", 2), ("carol", 2)],
    ("day", "cars"): [("alice", 2), ("carol", 1), ("bob", 1)],
}


def get_lb(client, user_id, window, metric):
    r = client.get(f"/leaderboard?window={window}&metric={metric}", headers=auth_headers(user_id))
    assert r.status_code == 200, r.text
    return r.json()


def entries(body):
    return [(e["rank"], e["handle"], e["score"]) for e in body["entries"]]


def expected_entries(window, metric):
    return [(i + 1, h, s) for i, (h, s) in enumerate(EXPECTED[(window, metric)])]


def test_shape_matches_contract(client, users):
    body = get_lb(client, users["alice"], "day", "coins")
    assert set(body) == LB_KEYS
    assert set(body["me"]) == ME_KEYS
    for e in body["entries"]:
        assert set(e) == ENTRY_KEYS


@pytest.mark.parametrize("window,metric", list(EXPECTED))
def test_top_list(client, users, window, metric):
    body = get_lb(client, users["alice"], window, metric)
    assert (body["window"], body["metric"]) == (window, metric)
    assert body["window_start"] == WINDOW_START[window]
    assert entries(body) == expected_entries(window, metric)
    for e in body["entries"]:
        assert e["user_id"] == users[e["handle"]]


def test_day_boundary(client, users, fake_feed):
    # now = Wed 10:00: the 03:05 catch (alice A3, 40) counts, the 02:50 one (bob B2, 60)
    # belongs to Tuesday's service day.
    body = get_lb(client, users["alice"], "day", "coins")
    scores = {e["handle"]: e["score"] for e in body["entries"]}
    assert scores.get("alice") == 70  # A3 40 + A4 30
    assert scores.get("bob") == 40  # B3 only

    # now = Wed 02:55, still service day Tue 11-24: the reverse holds.
    fake_feed.set_now(EARLIER_NOW)
    body = get_lb(client, users["alice"], "day", "coins")
    assert body["window_start"] == "2026-11-24T08:00:00Z"
    assert entries(body) == [(1, "bob", 180), (2, "carol", 30)]  # B1 120 + B2 60; C2 30
    assert body["me"] == {"rank": None, "user_id": users["alice"], "handle": "alice", "score": 0}


def test_week_boundary(client, users):
    # Monday 03:10 (A2, 60) is in this week; Sunday 23:00 (A1, 120) is not.
    body = get_lb(client, users["alice"], "week", "coins")
    assert body["me"]["score"] == 130  # A2 60 + A3 40 + A4 30
    all_time = get_lb(client, users["alice"], "all", "coins")
    assert all_time["me"]["score"] == 250  # + A1 120


def test_tie_is_stable(client, users):
    # bob and alice both have 250 all-time; bob reached it first (12:45Z vs 13:00Z), although
    # alice has the lower user id and the earlier handle.
    seen = {tuple(entries(get_lb(client, users["carol"], "all", "coins"))) for _ in range(5)}
    assert seen == {((1, "bob", 250), (2, "alice", 250), (3, "carol", 120))}


@pytest.mark.parametrize("window,metric", list(EXPECTED))
@pytest.mark.parametrize("handle", ["alice", "bob", "carol"])
def test_own_row(client, users, handle, window, metric):
    body = get_lb(client, users[handle], window, metric)
    rank, score = next(
        (i + 1, s) for i, (h, s) in enumerate(EXPECTED[(window, metric)]) if h == handle
    )
    assert body["me"] == {"rank": rank, "user_id": users[handle], "handle": handle, "score": score}


@pytest.mark.parametrize("window,metric", [("all", "coins"), ("day", "cars")])
def test_cache_isolation(client, users, window, metric):
    # Same (window, metric), same fake now, i.e. inside the 30 s cache: each caller must
    # still get their own row. Caching the whole response hands bob alice's row.
    a = get_lb(client, users["alice"], window, metric)
    b = get_lb(client, users["bob"], window, metric)
    assert a["entries"] == b["entries"]
    assert a["me"]["handle"] == "alice"
    assert b["me"]["handle"] == "bob"
    assert a["me"]["user_id"] == users["alice"]
    assert b["me"]["user_id"] == users["bob"]


def test_rank_over_50(client, users, db):
    conn, _ = db
    add_filler_users(conn, n=51, base_score=1000)  # scores 1000..1050, all above 250
    body = get_lb(client, users["alice"], "all", "coins")
    assert len(body["entries"]) == 50
    assert [e["rank"] for e in body["entries"]] == list(range(1, 51))
    assert body["entries"][0]["handle"] == "filler_50"  # 1050
    assert body["entries"][-1]["handle"] == "filler_01"  # 1001; filler_00 is rank 51
    assert "alice" not in {e["handle"] for e in body["entries"]}
    # 51 fillers, then bob (250, reached first), then alice.
    assert body["me"] == {"rank": 53, "user_id": users["alice"], "handle": "alice", "score": 250}


def test_no_token_is_401(client):
    assert client.get("/leaderboard?window=day&metric=coins").status_code == 401
