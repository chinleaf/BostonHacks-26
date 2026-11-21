"""B5: coins by tier, with the tier frozen on the catch row (invariants 3 and 5)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.types import COINS, Tier
from tests.catch.conftest import auth, payload
from tests.catch.fakes import NOW, obs


def post(client, token, body):
    return client.post("/catch", json=body, headers=auth(token))


def set_tier(db, tier: str | None, label: str = "1704") -> None:
    db.conn.execute("update cars set tier = %s where label = %s", (tier, label))


def ledger(db, catch_id: int) -> list[tuple[str, int]]:
    return db.conn.execute(
        "select source, delta from coin_ledger where catch_id = %s order by source", (catch_id,)
    ).fetchall()


def tier_at_catch(db, catch_id: int) -> str | None:
    return db.conn.execute(
        "select tier_at_catch from catches where id = %s", (catch_id,)
    ).fetchone()[0]


def later(feed, minutes: int) -> dict:
    """Move the clock and the train forward; return a fresh request at the new time."""
    feed.clock = NOW + timedelta(minutes=minutes)
    feed.observations = [obs(minutes - 1, "S0")]
    return payload(t_min=minutes - 1)


# 1 ---------------------------------------------------------------------------------------
def test_rare_first_catch_pays_40_plus_80(client, db):
    set_tier(db, "rare")
    body = post(client, db.token, payload()).json()
    assert body["verdict"] == "accepted", body
    assert (body["tier"], body["coins_awarded"], body["is_discovery"]) == ("rare", 120, True)
    assert ledger(db, body["catch_id"]) == [("catch", 40), ("discovery", 80)]
    assert tier_at_catch(db, body["catch_id"]) == "rare"


# 2 ---------------------------------------------------------------------------------------
def test_rare_repeat_catch_pays_40_once(client, db, feed):
    set_tier(db, "rare")
    assert post(client, db.token, payload()).json()["coins_awarded"] == 120
    before = db.count("coin_ledger")
    body = post(client, db.token, later(feed, 25)).json()  # past RIDE_WINDOW: not DUPLICATE
    assert body["verdict"] == "accepted", body
    assert (body["is_discovery"], body["coins_awarded"]) == (False, 40)
    assert db.count("coin_ledger") == before + 1
    assert ledger(db, body["catch_id"]) == [("catch", 40)]


# 3 ---------------------------------------------------------------------------------------
def test_tier_frozen_at_catch_time(client, db):
    set_tier(db, "rare")
    request = payload()
    first = post(client, db.token, request)
    catch_id = first.json()["catch_id"]

    set_tier(db, "common")  # the rarity job re-ranks the car

    assert tier_at_catch(db, catch_id) == "rare"
    assert ledger(db, catch_id) == [("catch", 40), ("discovery", 80)]
    retry = post(client, db.token, request)  # same idempotency key
    assert retry.content == first.content
    assert (retry.json()["tier"], retry.json()["coins_awarded"]) == ("rare", 120)


# 4 ---------------------------------------------------------------------------------------
def test_unranked_car_pays_common(client, db):
    set_tier(db, None)
    body = post(client, db.token, payload()).json()
    assert body["verdict"] == "accepted", body
    assert body["tier"] is None
    assert body["coins_awarded"] == 3 * COINS[Tier.COMMON]
    assert ledger(db, body["catch_id"]) == [("catch", 10), ("discovery", 20)]
    assert tier_at_catch(db, body["catch_id"]) is None


# 5 ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("tier", list(Tier), ids=[t.value for t in Tier])
def test_every_tier_pays_its_coins_value(client, db, tier):
    set_tier(db, tier.value)
    body = post(client, db.token, payload()).json()
    base = COINS[tier]
    assert ledger(db, body["catch_id"]) == [("catch", base), ("discovery", 2 * base)]
    assert (body["tier"], body["coins_awarded"]) == (tier.value, 3 * base)


# 6 ---------------------------------------------------------------------------------------
def test_ledger_is_the_only_coin_store(client, db, feed):
    set_tier(db, "rare")
    seen = []
    first_request = payload()
    seen.append(post(client, db.token, first_request).json()["coins_awarded"])  # 120
    seen.append(post(client, db.token, later(feed, 25)).json()["coins_awarded"])  # 40
    set_tier(db, "common")
    # A retry returns the stored result; it is not a new award, so it isn't counted again.
    assert post(client, db.token, first_request).json()["coins_awarded"] == 120
    seen.append(post(client, db.token, later(feed, 50)).json()["coins_awarded"])  # common: 10

    (total,) = db.conn.execute(
        "select coalesce(sum(delta), 0) from coin_ledger where user_id = %s", (db.user_id,)
    ).fetchone()
    assert seen == [120, 40, 10]
    assert total == sum(seen)

    counters = db.conn.execute(
        """
        select table_name, column_name from information_schema.columns
        where table_schema = 'public'
          and table_name <> 'coin_ledger'
          and (column_name ~* '(coin|balance|score|points|total|count)')
        """
    ).fetchall()
    assert counters == []
