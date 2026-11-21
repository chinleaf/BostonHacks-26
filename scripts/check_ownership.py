"""Fail if this workload branch touched paths it doesn't own (see OWNERSHIP.toml).

Usage: python scripts/check_ownership.py [--branch NAME] [--paths-from -] [--config PATH]

Paths checked (default): the union of `git diff --name-only main...HEAD`,
`git diff --name-only HEAD` (staged + unstaged) and untracked files, so it works before
committing. Only wl/* branches listed in OWNERSHIP.toml are enforced.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from functools import cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / "OWNERSHIP.toml"


@cache
def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate a path glob: ** spans segments, * and ? stay within one segment."""
    out: list[str] = []
    i, n = 0, len(pattern)
    while i < n:
        c = pattern[i]
        if pattern.startswith("**", i):
            at_start = i == 0 or pattern[i - 1] == "/"
            if at_start and pattern.startswith("**/", i):
                out.append("(?:.*/)?")  # zero or more leading segments
                i += 3
                continue
            if at_start and i + 2 == n and i > 0:
                out.pop()  # drop the escaped "/" before a trailing "/**"
                out.append("(?:/.*)?")
                i += 2
                continue
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches(path: str, globs: list[str]) -> bool:
    return any(glob_to_regex(g).match(path) for g in globs)


def load_config(path: Path = DEFAULT_CONFIG) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def violations(branch: str, paths: list[str], config: dict) -> list[str]:
    """Paths this branch may not touch. Unknown branches enforce nothing."""
    section = config.get("branches", {}).get(branch)
    if section is None:
        return []
    frozen = config.get("frozen", {}).get("paths", [])
    allow = section.get("allow", [])
    deny = section.get("deny", [])
    bad = []
    for p in paths:
        if matches(p, frozen) or matches(p, deny) or not matches(p, allow):
            bad.append(p)
    return bad


def _git(*args: str) -> list[str]:
    result = subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def changed_paths() -> list[str]:
    paths = set(_git("diff", "--name-only", "main...HEAD"))
    paths |= set(_git("diff", "--name-only", "HEAD"))
    paths |= set(_git("ls-files", "--others", "--exclude-standard"))
    return sorted(paths)


def current_branch() -> str:
    out = _git("rev-parse", "--abbrev-ref", "HEAD")
    return out[0] if out else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check workload path ownership.")
    parser.add_argument("--branch", help="branch name (default: current git branch)")
    parser.add_argument("--paths-from", help="'-' to read newline-separated paths from stdin")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args(argv)

    config = load_config(args.config)
    branch = args.branch or current_branch()
    if not branch.startswith("wl/") or branch not in config.get("branches", {}):
        print(f"ownership: branch '{branch}' is not a workload branch; not enforced")
        return 0

    if args.paths_from == "-":
        paths = [line.strip() for line in sys.stdin.read().splitlines() if line.strip()]
    elif args.paths_from:
        parser.error("--paths-from only supports '-' (stdin)")
    else:
        paths = changed_paths()

    bad = violations(branch, paths, config)
    if bad:
        for p in bad:
            print(f"ownership: {branch} may not touch {p}")
        return 1
    print(f"ownership: OK ({len(paths)} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
