"""Sign in with Apple: verify an identity token against Apple's published JWKS.

Checks the RS256 signature with the key named by the token's `kid`, plus `iss`, `aud`
(= APPLE_BUNDLE_ID) and `exp`. The JWKS is cached for one hour. An unknown `kid` (Apple
rotated keys) forces a refetch, at most once per MIN_REFETCH_S, so junk tokens can't make us
hammer Apple. Timing uses time.monotonic: app/auth is outside the one-clock rule.
"""

from __future__ import annotations

import asyncio
import time

import httpx
import jwt

from app.core.config import get_settings

APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"
APPLE_ISSUER = "https://appleid.apple.com"
JWKS_TTL_S = 3600.0
MIN_REFETCH_S = 60.0
FETCH_TIMEOUT_S = 5.0


class InvalidAppleToken(Exception):
    """The token is not a valid identity token for this app."""


class AppleUnavailable(Exception):
    """Apple's JWKS could not be fetched; not the player's fault."""


_monotonic = time.monotonic  # tests replace this

_jwks: dict | None = None
_fetched_at: float | None = None
_lock = asyncio.Lock()


def clear_cache() -> None:
    global _jwks, _fetched_at
    _jwks = None
    _fetched_at = None


async def _fetch_jwks() -> dict:
    """The only network call. Tests replace this."""
    try:
        async with httpx.AsyncClient(timeout=FETCH_TIMEOUT_S) as client:
            r = await client.get(APPLE_JWKS_URL)
            r.raise_for_status()
            doc = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise AppleUnavailable(f"JWKS fetch failed: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("keys"), list):
        raise AppleUnavailable("JWKS response has no 'keys' list")
    return doc


def _find(doc: dict | None, kid: str) -> dict | None:
    if doc is None:
        return None
    return next((k for k in doc["keys"] if isinstance(k, dict) and k.get("kid") == kid), None)


async def _jwk_for(kid: str) -> dict | None:
    global _jwks, _fetched_at
    async with _lock:
        now = _monotonic()
        age = None if _fetched_at is None else now - _fetched_at
        expired = age is None or age >= JWKS_TTL_S
        if expired or (_find(_jwks, kid) is None and age >= MIN_REFETCH_S):
            _jwks = await _fetch_jwks()
            _fetched_at = now
        return _find(_jwks, kid)


async def verify_identity_token(token: str) -> str:
    """Return Apple's `sub` for a valid identity token, or raise InvalidAppleToken.

    Raises AppleUnavailable if Apple's keys can't be fetched.
    """
    bundle_id = get_settings().require("apple_bundle_id")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise InvalidAppleToken(f"malformed token: {exc}") from exc
    kid = header.get("kid")
    if header.get("alg") != "RS256" or not isinstance(kid, str):
        raise InvalidAppleToken("token must be RS256 with a kid")

    jwk = await _jwk_for(kid)
    if jwk is None:
        raise InvalidAppleToken("unknown signing key")
    try:
        key = jwt.PyJWK(jwk, algorithm="RS256").key
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=bundle_id,
            issuer=APPLE_ISSUER,
            options={"require": ["iss", "aud", "exp", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidAppleToken(str(exc)) from exc
    sub = claims["sub"]
    if not isinstance(sub, str) or not sub:
        raise InvalidAppleToken("empty sub")
    return sub
