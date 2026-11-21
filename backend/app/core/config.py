"""Environment settings. Read fresh from os.environ on every call; nothing is cached.

A missing required value raises only when it is used (Settings.require), never at import.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime


class MissingSetting(RuntimeError):
    pass


def _str(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def _bool(name: str) -> bool:
    return os.environ.get(name, "").strip() == "1"


def _aware_dt(name: str) -> datetime | None:
    raw = _str(name)
    if raw is None:
        return None
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        raise ValueError(f"{name} must include a UTC offset, e.g. 2026-11-21T17:00:00Z")
    return dt


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    test_database_url: str | None
    jwt_secret: str | None
    apple_bundle_id: str | None
    mbta_api_key: str | None
    dev_auth: bool
    feed_embedded: bool
    feed_write: bool
    feed_mode: str
    replay_fixture: str | None
    replay_at: datetime | None

    def require(self, field: str) -> str:
        """Return a required string setting, or raise naming its env var."""
        value = getattr(self, field)
        if not value:
            raise MissingSetting(f"{field.upper()} is not set")
        return value


def get_settings() -> Settings:
    return Settings(
        database_url=_str("DATABASE_URL"),
        test_database_url=_str("TEST_DATABASE_URL"),
        jwt_secret=_str("JWT_SECRET"),
        apple_bundle_id=_str("APPLE_BUNDLE_ID"),
        mbta_api_key=_str("MBTA_API_KEY"),
        dev_auth=_bool("DEV_AUTH"),
        feed_embedded=_bool("FEED_EMBEDDED"),
        feed_write=_bool("FEED_WRITE"),
        feed_mode=_str("FEED_MODE") or "live",
        replay_fixture=_str("REPLAY_FIXTURE"),
        replay_at=_aware_dt("REPLAY_AT"),
    )
