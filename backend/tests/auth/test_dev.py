"""POST /auth/dev: enabled only with DEV_AUTH=1, otherwise indistinguishable from no route."""

from __future__ import annotations

import json

import pytest

from app.auth.router import CONTRACT_DIR
from app.auth.tokens import verify
from tests.auth.conftest import users_count

EXAMPLES = CONTRACT_DIR / "examples"
TOKEN_KEYS = list(json.loads((EXAMPLES / "auth_token.json").read_text(encoding="utf-8")))
NOT_FOUND = (EXAMPLES / "error_not_found.json").read_bytes()


@pytest.mark.parametrize("value", [None, "0", "", "true"])
@pytest.mark.parametrize("body", [{"handle": "parkstreet"}, {"handle": "BAD HANDLE"}, {}])
def test_disabled_is_404(client, monkeypatch, value, body):
    if value is not None:
        monkeypatch.setenv("DEV_AUTH", value)
    r = client.post("/auth/dev", json=body)
    assert r.status_code == 404
    assert r.content == NOT_FOUND


def test_disabled_creates_no_user(client, db):
    client.post("/auth/dev", json={"handle": "parkstreet"})
    assert users_count(db) == 0


def test_enabled_creates_user(client, db, monkeypatch):
    monkeypatch.setenv("DEV_AUTH", "1")
    r = client.post("/auth/dev", json={"handle": "parkstreet"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert list(body) == TOKEN_KEYS
    assert body["handle"] == "parkstreet"

    rows = db.execute("select id, auth_sub, handle from users").fetchall()
    assert rows == [(body["user_id"], "dev:parkstreet", "parkstreet")]
    assert verify(body["token"]) == body["user_id"]

    me = client.get("/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200


def test_enabled_same_handle_twice_is_one_user(client, db, monkeypatch):
    monkeypatch.setenv("DEV_AUTH", "1")
    a = client.post("/auth/dev", json={"handle": "alewife"}).json()
    b = client.post("/auth/dev", json={"handle": "alewife"}).json()
    assert users_count(db) == 1
    assert a["user_id"] == b["user_id"]


def test_enabled_bad_handle_is_422(client, db, monkeypatch):
    monkeypatch.setenv("DEV_AUTH", "1")
    r = client.post("/auth/dev", json={"handle": "No Spaces!"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert users_count(db) == 0
