"""Invariant 1 (one clock): catch, read and rarity code never read the wall clock."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[2] / "app"
GUARDED_DIRS = ["catch", "read", "rarity"]

FORBIDDEN = {
    "datetime.datetime.now",
    "datetime.datetime.utcnow",
    "datetime.datetime.today",
    "datetime.date.today",
    "time.time",
    "time.time_ns",
}


def _aliases(tree: ast.AST) -> dict[str, str]:
    """Local name -> fully qualified name, for imports of datetime and time."""
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name in ("datetime", "time"):
                    names[a.asname or a.name] = a.name
        elif isinstance(node, ast.ImportFrom) and node.module in ("datetime", "time"):
            for a in node.names:
                names[a.asname or a.name] = f"{node.module}.{a.name}"
    return names


def _qualname(node: ast.AST, aliases: dict[str, str]) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name) or node.id not in aliases:
        return None  # e.g. get_feed().now() or feed.now(): not an imported clock
    parts.append(aliases[node.id])
    return ".".join(reversed(parts))


def find_wallclock(source: str) -> list[int]:
    """Line numbers of wall-clock reads in source."""
    tree = ast.parse(source)
    aliases = _aliases(tree)
    hits: set[int] = set()
    for node in ast.walk(tree):
        is_load = isinstance(getattr(node, "ctx", None), ast.Load)
        if (
            isinstance(node, (ast.Attribute, ast.Name))
            and is_load
            and _qualname(node, aliases) in FORBIDDEN
        ):
            hits.add(node.lineno)
    return sorted(hits)


@pytest.mark.parametrize(
    "src",
    [
        "import datetime\nx = datetime.datetime.now()",
        "import datetime as dt\nx = dt.datetime.now()",
        "from datetime import datetime\nx = datetime.now()",
        "from datetime import datetime\nx = datetime.utcnow()",
        "from datetime import datetime\nx = datetime.today()",
        "from datetime import datetime as D\nx = D.now()",
        "from datetime import date\nx = date.today()",
        "import datetime\nx = datetime.date.today()",
        "import time\nx = time.time()",
        "import time\nx = time.time_ns()",
        "import time as t\nx = t.time()",
        "from time import time\nx = time()",
        "from time import time_ns as ns\nx = ns()",
        "from datetime import datetime\nclock = datetime.now",
    ],
)
def test_flags_wallclock(src):
    assert find_wallclock(src) == [2]


@pytest.mark.parametrize(
    "src",
    [
        "from app.feed import get_feed\nx = get_feed().now()",
        "x = feed.now()",
        "from datetime import datetime, timedelta\nx = datetime(2026, 1, 1) + timedelta(1)",
        "from datetime import datetime\nx = datetime.fromisoformat('2026-01-01T00:00:00Z')",
        "import time\ntime.sleep(0)",
        "now = 1\nx = now",
    ],
)
def test_allows_feed_clock_and_non_clock_calls(src):
    assert find_wallclock(src) == []


def test_reports_line_numbers():
    src = "import time\n\n\nx = 1\ny = time.time()\n"
    assert find_wallclock(src) == [5]


def test_guarded_code_has_no_wallclock():
    hits = []
    for d in GUARDED_DIRS:
        for path in sorted((APP_DIR / d).rglob("*.py")):
            for line in find_wallclock(path.read_text(encoding="utf-8")):
                hits.append(f"{path.relative_to(APP_DIR.parent).as_posix()}:{line}")
    assert hits == [], f"wall-clock reads in guarded code (use get_feed().now()): {hits}"
