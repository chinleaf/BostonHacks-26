from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth.router import CONTRACT_DIR
from app.auth.tokens import mint, verify
from app.core.types import COINS, DISCOVERY_MULTIPLIER, ReasonCode, Tier
from app.main import app

EXAMPLES = CONTRACT_DIR / "examples"
SECRET = "test-secret-for-b1-core-tests-only-0123456789"

CATCH_BODY = json.loads((EXAMPLES / "catch_request.json").read_text(encoding="utf-8"))

PROTECTED = [
    ("POST", "/catch", CATCH_BODY),
    ("GET", "/me", None),
    ("GET", "/dex?line=red", None),
    ("GET", "/cars/1704", None),
    ("GET", "/leaderboard?window=day&metric=coins", None),
]


@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def example(name: str) -> bytes:
    return (EXAMPLES / name).read_bytes()


# /auth/* (B2) and POST /catch (B4) are real now; tests/auth and tests/catch cover their
# bodies. Their 401s stay below, in PROTECTED.
@pytest.mark.parametrize(
    "method,path,body,auth_needed,example_name",
    [
        ("GET", "/health", None, False, "health.json"),
        ("GET", "/me", None, True, "me.json"),
        ("GET", "/dex?line=red", None, True, "dex_red.json"),
        ("GET", "/cars/1704", None, True, "car_detail.json"),
        ("GET", "/leaderboard?window=day&metric=coins", None, True, "leaderboard_day_coins.json"),
    ],
)
def test_stub_serves_example_byte_for_byte(client, method, path, body, auth_needed, example_name):
    headers = auth(mint(42)) if auth_needed else {}
    r = client.request(method, path, json=body, headers=headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.content == example(example_name)


def _expired_token() -> str:
    past = datetime.now(UTC) - timedelta(days=1)
    return jwt.encode(
        {"sub": "42", "iat": past - timedelta(days=30), "exp": past}, SECRET, algorithm="HS256"
    )


def _wrong_secret_token() -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": "42", "iat": now, "exp": now + timedelta(days=1)},
        "some-other-secret-0123456789abcdef",
        algorithm="HS256",
    )


BAD_AUTH = {
    "missing": dict,
    "basic": lambda: {"Authorization": "Basic x"},
    "expired": lambda: auth(_expired_token()),
    "wrong_secret": lambda: auth(_wrong_secret_token()),
}


@pytest.mark.parametrize("case", list(BAD_AUTH))
@pytest.mark.parametrize("method,path,body", PROTECTED)
def test_protected_endpoints_401(client, method, path, body, case):
    r = client.request(method, path, json=body, headers=BAD_AUTH[case]())
    assert r.status_code == 401
    assert r.content == example("error.json")


# /auth/* became real in B2, so its success bodies are covered by tests/auth. What stays
# contract-level here (and needs no DB) is the disabled dev login looking like a missing route.
@pytest.mark.parametrize("body", [{"handle": "parkstreet"}, {"handle": "X!"}])
def test_dev_auth_disabled_is_404(client, monkeypatch, body):
    monkeypatch.delenv("DEV_AUTH", raising=False)
    r = client.post("/auth/dev", json=body)
    assert r.status_code == 404
    assert r.content == example("error_not_found.json")


def test_unknown_route_404(client):
    r = client.get("/nope")
    assert r.status_code == 404
    assert r.content == example("error_not_found.json")


def test_bad_line_422(client):
    r = client.get("/dex?line=purple", headers=auth(mint(42)))
    assert r.status_code == 422
    body = r.json()
    assert list(body) == ["error"]
    assert list(body["error"]) == ["code", "message"]
    assert body["error"]["code"] == "VALIDATION_ERROR"


def test_mint_verify_roundtrip():
    assert verify(mint(42)) == 42


def test_rejected_examples_cover_reason_codes():
    codes = {p.stem.removeprefix("catch_rejected_") for p in EXAMPLES.glob("catch_rejected_*.json")}
    assert codes == {c.value for c in ReasonCode}
    assert [c.value for c in ReasonCode] == [
        "UNKNOWN_CAR",
        "FEED_STALE",
        "NOT_RUNNING",
        "STALE_LOCATION",
        "TOO_FAR",
        "SAME_TRAIN",
        "DUPLICATE",
        "TOO_FAST",
    ]


def test_example_files_wellformed_and_documented():
    api_md = (CONTRACT_DIR / "api.md").read_text(encoding="utf-8")
    files = sorted(EXAMPLES.glob("*.json"))
    assert files
    for path in files:
        raw = path.read_bytes()
        json.loads(raw.decode("utf-8"))
        assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), path.name
        assert b"\r" not in raw, path.name
        assert path.name in api_md, f"{path.name} not referenced in contract/api.md"


def test_example_timestamps_have_no_fractional_seconds():
    pattern = re.compile(rb'"\d{4}-\d{2}-\d{2}T[^"]*"')
    for path in EXAMPLES.glob("*.json"):
        for ts in pattern.findall(path.read_bytes()):
            assert re.fullmatch(rb'"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"', ts), (path.name, ts)


def test_me_example_pinned():
    # The stub and the byte test both read me.json, so pin its exact bytes here too.
    # C1's live check expects "0 coins" from the mocked /me.
    assert example("me.json") == (
        b'{\n  "user_id": 42,\n  "handle": "parkstreet",\n  "coins": 0,\n'
        b'  "cars_discovered": 0,\n  "times_ridden": 0,\n  "rank_day": null,\n'
        b'  "rank_week": null,\n  "rank_all": null\n}\n'
    )


def test_coins():
    assert COINS == {
        Tier.COMMON: 10,
        Tier.UNCOMMON: 20,
        Tier.RARE: 40,
        Tier.EPIC: 80,
        Tier.LEGENDARY: 200,
    }
    assert DISCOVERY_MULTIPLIER == 3
