"""FastAPI auth dependency. No DB lookup: the token's sub is the user id."""

from __future__ import annotations

from fastapi import Header

from app.auth.tokens import InvalidToken, verify
from app.core.types import ApiError


def _unauthorized() -> ApiError:
    return ApiError(401, "UNAUTHORIZED", "Missing or invalid token")


async def current_user(authorization: str | None = Header(None)) -> int:
    if not authorization:
        raise _unauthorized()
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized()
    try:
        return verify(token.strip())
    except InvalidToken:
        raise _unauthorized() from None
