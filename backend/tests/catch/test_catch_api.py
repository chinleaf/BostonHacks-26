"""POST /catch end to end against the test DB, with B3's fakes for the feed and stations."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta

import httpx

from app.auth.router import CONTRACT_DIR
from app.core import db as core_db
from app.core.types import COINS, Tier
from app.main import app
from tests.auth.conftest import _loop_factory
from tests.catch.conftest import auth, payload
from tests.catch.fakes import NOW, obs

EXAMPLES = CONTRACT_DIR / "examples"
RARE = COINS[Tier.RARE]  # conftest seeds 1704 and 1705 as rare (B5: coins by tier)
RARE_LEDGER = [("catch", RARE), ("discovery", 2 * RARE)]
ACCEPTED_KEYS = list(json.loads((EXAMPLES / "catch_accepted.json").read_text(encoding="utf-8")))
TOO_FAR_KEYS = list(
    json.loads((EXAMPLES / "catch_rejected_TOO_FAR.json").read_text(encoding="utf-8"))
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
    assert list(body) == TOO_FAR_KEYS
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
