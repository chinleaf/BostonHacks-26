"""Rarity tests reuse the feed DB fixtures (test DB name must end in _test, never skips)."""

from __future__ import annotations

import sys

from tests.feed.conftest import conn, test_db_url  # noqa: F401

if sys.platform == "win32":
    from tests.feed.conftest import event_loop_policy  # noqa: F401
