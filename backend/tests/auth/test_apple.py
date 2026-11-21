"""POST /auth/apple: Apple identity token -> upserted user -> our token."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.auth import apple
from app.auth.router import CONTRACT_DIR
from app.auth.tokens import verify
from tests.auth.conftest import BUNDLE_ID, JWT_SECRET, apple_token, users_count

EXAMPLES = CONTRACT_DIR / "examples"
TOKEN_KEYS = list(json.loads((EXAMPLES / "auth_token.json").read_text(encoding="utf-8")))
UNAUTHORIZED = (EXAMPLES / "error.json").read_bytes()


def sign_in(client, token: str):
    return client.post("/auth/apple", json={"identity_token": token})


def test_valid_token_creates_user_and_returns_our_token(client, db, fake_jwks, apple_key):
    r = sign_in(client, apple_token(apple_key, sub="apple-sub-1"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert list(body) == TOKEN_KEYS

    row = db.execute("select id, auth_sub, handle from users").fetchall()
    assert len(row) == 1
    user_id, auth_sub, handle = row[0]
    assert auth_sub == "apple:apple-sub-1"
    assert body["user_id"] == user_id
    assert body["handle"] == handle
    assert verify(body["token"]) == user_id

    exp = jwt.decode(body["token"], JWT_SECRET, algorithms=["HS256"])["exp"]
    assert body["expires_at"] == datetime.fromtimestamp(exp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert timedelta(days=29) < datetime.fromtimestamp(exp, UTC) - datetime.now(UTC)


def test_our_token_opens_protected_endpoint(client, db, fake_jwks, apple_key):
    token = sign_in(client, apple_token(apple_key)).json()["token"]
    assert client.get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_same_sub_twice_is_one_user(client, db, fake_jwks, apple_key):
    first = sign_in(client, apple_token(apple_key, sub="repeat-sub")).json()
    second = sign_in(client, apple_token(apple_key, sub="repeat-sub")).json()
    assert users_count(db) == 1
    assert first["user_id"] == second["user_id"]
    assert first["handle"] == second["handle"]


def test_different_subs_are_different_users(client, db, fake_jwks, apple_key):
    a = sign_in(client, apple_token(apple_key, sub="sub-a")).json()
    b = sign_in(client, apple_token(apple_key, sub="sub-b")).json()
    assert users_count(db) == 2
    assert a["user_id"] != b["user_id"]
    assert a["handle"] != b["handle"]


@pytest.mark.parametrize(
    "case",
    ["wrong_key", "expired", "wrong_aud", "wrong_iss", "unknown_kid", "garbage", "hs256"],
)
def test_bad_token_is_401_and_creates_no_user(client, db, fake_jwks, apple_key, other_key, case):
    tokens = {
        "wrong_key": lambda: apple_token(other_key),
        "expired": lambda: apple_token(apple_key, exp_delta=timedelta(minutes=-1)),
        "wrong_aud": lambda: apple_token(apple_key, aud="com.someone.else"),
        "wrong_iss": lambda: apple_token(apple_key, iss="https://evil.example.com"),
        "unknown_kid": lambda: apple_token(apple_key, kid="not-a-real-kid"),
        "garbage": lambda: "not.a.jwt",
        # Symmetric token keyed with something public: classic alg-confusion attempt.
        "hs256": lambda: jwt.encode(
            {
                "iss": apple.APPLE_ISSUER,
                "aud": BUNDLE_ID,
                "sub": "x",
                "exp": datetime.now(UTC) + timedelta(minutes=5),
            },
            "public-ish-secret-0123456789abcdef",
            algorithm="HS256",
            headers={"kid": "test-kid-1"},
        ),
    }
    r = sign_in(client, tokens[case]())
    assert r.status_code == 401
    assert r.content == UNAUTHORIZED
    assert users_count(db) == 0


def test_jwks_unavailable_is_contract_401(client, db, fake_jwks, apple_key, monkeypatch, caplog):
    # The contract lists only 401 for /auth/apple; the real reason is logged, not returned.
    async def unreachable() -> dict:
        raise apple.AppleUnavailable("JWKS fetch failed: simulated timeout")

    monkeypatch.setattr(apple, "_fetch_jwks", unreachable)
    token = apple_token(apple_key)
    with caplog.at_level("WARNING"):
        r = sign_in(client, token)
    assert r.status_code == 401
    assert r.content == UNAUTHORIZED
    assert users_count(db) == 0
    assert "unavailable" in caplog.text
    assert token not in caplog.text


def test_empty_bundle_id_is_401(client, db, fake_jwks, apple_key, monkeypatch):
    monkeypatch.setenv("APPLE_BUNDLE_ID", "")
    r = sign_in(client, apple_token(apple_key))
    assert r.status_code == 401
    assert r.content == UNAUTHORIZED
    assert users_count(db) == 0


def test_jwks_cached_for_one_hour(client, db, fake_jwks, apple_key, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(apple, "_monotonic", lambda: clock[0])

    assert sign_in(client, apple_token(apple_key)).status_code == 200
    assert sign_in(client, apple_token(apple_key)).status_code == 200
    assert fake_jwks.calls == 1

    clock[0] += 3599
    assert sign_in(client, apple_token(apple_key)).status_code == 200
    assert fake_jwks.calls == 1

    clock[0] += 2  # past one hour
    assert sign_in(client, apple_token(apple_key)).status_code == 200
    assert fake_jwks.calls == 2


def test_unknown_kid_refetch_is_rate_limited(client, db, fake_jwks, apple_key, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(apple, "_monotonic", lambda: clock[0])
    assert sign_in(client, apple_token(apple_key)).status_code == 200
    assert fake_jwks.calls == 1

    # A flood of unknown kids must not turn into a flood of requests to Apple.
    for _ in range(5):
        assert sign_in(client, apple_token(apple_key, kid="rotated")).status_code == 401
    assert fake_jwks.calls == 1

    clock[0] += apple.MIN_REFETCH_S + 1
    assert sign_in(client, apple_token(apple_key, kid="rotated")).status_code == 401
    assert fake_jwks.calls == 2


def test_missing_identity_token_is_422(client, db, fake_jwks):
    r = client.post("/auth/apple", json={})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
