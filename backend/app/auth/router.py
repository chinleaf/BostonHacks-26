"""Sign-in endpoints (B2): POST /auth/apple and POST /auth/dev.

Both upsert a user and return our own token in the shape of contract/examples/auth_token.json.

serve_example and CONTRACT_DIR stay here: the feed, catch and read stub routers and
tests/core import them from this module.
"""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import jwt
import psycopg
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.auth import apple
from app.auth.tokens import mint
from app.core.config import get_settings
from app.core.db import get_conn
from app.core.types import ApiError

CONTRACT_DIR = Path(
    os.environ.get("CONTRACT_DIR") or Path(__file__).resolve().parents[3] / "contract"
)


def serve_example(name: str, status: int = 200) -> Response:
    """Serve a contract example file from disk, byte for byte."""
    return Response(
        content=(CONTRACT_DIR / "examples" / name).read_bytes(),
        status_code=status,
        media_type="application/json",
    )


router = APIRouter()

Conn = Annotated[psycopg.AsyncConnection, Depends(get_conn)]


class AppleSignIn(BaseModel):
    identity_token: str


class DevSignIn(BaseModel):
    handle: str = Field(pattern=r"^[a-z0-9_]{3,20}$")


# Upsert by auth_sub. The no-op update makes RETURNING yield the existing row, and keeps the
# existing handle, so a second sign-in never creates or renames a user.
UPSERT_USER = """
insert into users (auth_sub, handle) values (%s, %s)
on conflict (auth_sub) do update set auth_sub = excluded.auth_sub
returning id, handle
"""


async def _upsert_user(
    conn: psycopg.AsyncConnection, auth_sub: str, handle: str
) -> tuple[int, str]:
    async with conn.transaction():
        cur = await conn.execute(UPSERT_USER, (auth_sub, handle))
        user_id, stored_handle = await cur.fetchone()
    return user_id, stored_handle


def _token_response(user_id: int, handle: str) -> dict:
    token = mint(user_id)
    # Read exp back from the token we just minted so expires_at can never disagree with it.
    exp = jwt.decode(token, options={"verify_signature": False})["exp"]
    expires_at = datetime.fromtimestamp(exp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"token": token, "expires_at": expires_at, "user_id": user_id, "handle": handle}


def apple_handle(sub: str) -> str:
    """Default handle for an Apple user: stable, 16 chars, matches the dev-handle pattern."""
    return "rider_" + hashlib.sha256(sub.encode()).hexdigest()[:10]


@router.post("/auth/apple")
async def auth_apple(body: AppleSignIn, conn: Conn) -> dict:
    try:
        sub = await apple.verify_identity_token(body.identity_token)
    except apple.InvalidAppleToken:
        raise ApiError(401, "UNAUTHORIZED", "Missing or invalid token") from None
    except apple.AppleUnavailable:
        raise ApiError(
            503, "APPLE_UNAVAILABLE", "Could not reach Apple to verify sign-in"
        ) from None
    user_id, handle = await _upsert_user(conn, f"apple:{sub}", apple_handle(sub))
    return _token_response(user_id, handle)


def require_dev_auth() -> None:
    """Without DEV_AUTH=1 the route looks exactly like a missing one, before body validation."""
    if not get_settings().dev_auth:
        raise ApiError(404, "NOT_FOUND", "Not found")


@router.post("/auth/dev", dependencies=[Depends(require_dev_auth)])
async def auth_dev(body: DevSignIn, conn: Conn) -> dict:
    user_id, handle = await _upsert_user(conn, f"dev:{body.handle}", body.handle)
    return _token_response(user_id, handle)
