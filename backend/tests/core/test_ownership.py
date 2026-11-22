from __future__ import annotations

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]

_spec = importlib.util.spec_from_file_location(
    "check_ownership", REPO_ROOT / "scripts" / "check_ownership.py"
)
check_ownership = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_ownership)

CONFIG = check_ownership.load_config(REPO_ROOT / "OWNERSHIP.toml")


def v(branch: str, path: str) -> list[str]:
    return check_ownership.violations(branch, [path], CONFIG)


def test_d_may_not_touch_xcode_project():
    assert v("wl/d-collection", "ios/TDex.xcodeproj/project.pbxproj") != []


# E1: Collection/ moved from D to C (these replace the M0 "D owns Collection" cases).
def test_c_owns_collection_after_e1():
    assert v("wl/c-ios-catch", "ios/TDex/Collection/DexRootView.swift") == []
    assert v("wl/c-ios-catch", "ios/TDexTests/Collection/DexTests.swift") == []
    assert v("wl/c-ios-catch", "ios/TDex/Catch/CatchRootView.swift") == []


def test_d_may_not_touch_collection_after_e1():
    assert v("wl/d-collection", "ios/TDex/Collection/DexRootView.swift") != []
    assert v("wl/d-collection", "ios/TDexTests/Collection/DexTests.swift") != []


def test_d_still_owns_queries_after_e1():
    assert v("wl/d-collection", "backend/app/read/queries.py") == []


def test_c_still_may_not_touch_read_router_after_e1():
    assert v("wl/c-ios-catch", "backend/app/read/router.py") != []


def test_c_owns_stations_carve_out():
    assert v("wl/c-ios-catch", "backend/app/read/stations.py") == []
    assert v("wl/c-ios-catch", "backend/tests/read/test_me_stations.py") == []


def test_c_may_not_touch_rest_of_read():
    assert v("wl/c-ios-catch", "backend/app/read/router.py") != []


def test_d_may_not_touch_stations_carve_out():
    assert v("wl/d-collection", "backend/app/read/stations.py") != []
    assert v("wl/d-collection", "backend/tests/read/test_me_stations.py") != []


def test_d_still_owns_rest_of_read():
    assert v("wl/d-collection", "backend/app/read/queries.py") == []


def test_b_migration_range_and_frozen():
    assert v("wl/b-catch", "backend/migrations/200_x.sql") == []
    assert v("wl/b-catch", "backend/migrations/000_schema.sql") != []
    assert v("wl/b-catch", "backend/app/core/types.py") != []
    assert v("wl/b-catch", "backend/migrations/400_x.sql") != []


@pytest.mark.parametrize("branch", ["main", "wl/unknown", "feature/x"])
def test_unenforced_branches(branch):
    paths = ["CLAUDE.md", "ios/TDex.xcodeproj/project.pbxproj", "backend/app/core/types.py"]
    assert check_ownership.violations(branch, paths, CONFIG) == []


@pytest.mark.parametrize(
    "glob,path,expected",
    [
        ("backend/migrations/2??_*.sql", "backend/migrations/200_x.sql", True),
        ("backend/migrations/2??_*.sql", "backend/migrations/20_x.sql", False),
        ("backend/migrations/2??_*.sql", "backend/migrations/200_a/b.sql", False),
        ("ios/**", "ios/TDex/App/TDexApp.swift", True),
        ("ios/**", "iosX/a", False),
        ("a/*.py", "a/b/c.py", False),
        ("a/**/c.py", "a/c.py", True),
        ("a/**/c.py", "a/x/y/c.py", True),
    ],
)
def test_glob_semantics(glob, path, expected):
    assert check_ownership.matches(path, [glob]) is expected


def _owners(path: str) -> list[str]:
    owners = []
    if check_ownership.matches(path, CONFIG["frozen"]["paths"]):
        owners.append("frozen")
    for name, sec in CONFIG["branches"].items():
        if check_ownership.matches(path, sec.get("allow", [])) and not check_ownership.matches(
            path, sec.get("deny", [])
        ):
            owners.append(name)
    return owners


def test_every_tracked_path_has_exactly_one_owner():
    files = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    problems = {p: _owners(p) for p in files if p and len(_owners(p)) != 1}
    assert problems == {}, f"paths with zero or multiple owners: {problems}"


def test_frozen_section_matches_claude_md():
    text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if ln.startswith("**Frozen after M0**"))
    listed = line.split("):", 1)[1].split("`. ", 1)[0] + "`"
    expected = re.findall(r"`([^`]+)`", listed)
    assert "LICENSE" in expected and "CLAUDE.md" in expected
    missing = [p for p in expected if p not in CONFIG["frozen"]["paths"]]
    assert missing == []
