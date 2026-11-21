"""Our own HS256 session tokens.

iat/exp use wall-clock time on purpose: app/auth is outside the one-clock rule, and token
expiry is real-world time, not service time.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import get_settings

ALGORITHM = "HS256"
TOKEN_TTL = timedelta(days=30)


class InvalidToken(Exception):
    pass


def _secret() -> str:
    return get_settings().require("jwt_secret")


def mint(user_id: int) -> str:
    issued = datetime.now(UTC)
    claims = {"sub": str(user_id), "iat": issued, "exp": issued + TOKEN_TTL}
    return jwt.encode(claims, _secret(), algorithm=ALGORITHM)


def verify(token: str) -> int:
    """Return the user id in a valid token, or raise InvalidToken."""
    try:
        claims = jwt.decode(
            token, _secret(), algorithms=[ALGORITHM], options={"require": ["sub", "exp"]}
        )
        return int(claims["sub"])
    except (jwt.PyJWTError, ValueError, TypeError, KeyError) as exc:
        raise InvalidToken(str(exc)) from exc
