"""Run verify() over a scenarios file and print scenario -> verdict.

Usage (from backend/): python -m app.catch.verify_cli tests/catch/scenarios.json

Dev tool: it imports tests.catch.fakes lazily, so it only works from backend/. It never reads
the clock; `now` is fakes.NOW. Exits 1 if any scenario's verdict differs from `expected`.

Scenario format (a JSON list):
  {"name", "feed_age_s", "known_car", "expected": "ACCEPTED" | <ReasonCode>,
   "observations": [{"t_min", "station", "vehicle", "trip", "cars", "platform",
                     "offset_east_m", "offset_north_m"}],   # an offset -> no stop_id
   "prior": [{"t_min", "station", "car_label", "accepted", "vehicle", "trip",
              "offset_east_m", "offset_north_m"}],
   "request": {"car_label", "station", "t_min", "accuracy_m",
               "offset_east_m", "offset_north_m"}}
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.catch.verify import verify


def _observation(fakes, o: dict):
    common = {
        "vehicle": o.get("vehicle", "V1"),
        "trip": o.get("trip", "T1"),
        "cars": tuple(o.get("cars", ("1704", "1705"))),
    }
    east, north = o.get("offset_east_m", 0.0), o.get("offset_north_m", 0.0)
    if east or north:
        lat, lon = fakes.point(o["station"], east, north)
        return fakes.obs_at(o["t_min"], lat, lon, **common)
    return fakes.obs(o["t_min"], o["station"], platform=o.get("platform", 1), **common)


def evaluate(path: str | Path) -> list[tuple[str, str, str, float | None]]:
    """(name, expected, got, min_distance_m) per scenario."""
    from tests.catch import fakes  # lazy: dev tool, run from backend/

    rows = []
    for sc in json.loads(Path(path).read_text(encoding="utf-8")):
        r = sc["request"]
        req = fakes.fix(
            r["station"],
            r["t_min"],
            accuracy_m=r.get("accuracy_m", 20.0),
            offset_east_m=r.get("offset_east_m", 0.0),
            offset_north_m=r.get("offset_north_m", 0.0),
            car_label=r.get("car_label", "1704"),
        )
        feed = fakes.FakeFeed(
            [_observation(fakes, o) for o in sc.get("observations", [])],
            age_s=sc.get("feed_age_s", 0.0),
        )
        priors = [
            fakes.prior(
                p["t_min"],
                p["station"],
                car_label=p.get("car_label", "1705"),
                accepted=p.get("accepted", True),
                vehicle=p.get("vehicle", "V1"),
                trip=p.get("trip", "T1"),
                offset_east_m=p.get("offset_east_m", 0.0),
                offset_north_m=p.get("offset_north_m", 0.0),
            )
            for p in sc.get("prior", [])
        ]
        v = verify(req, feed, fakes.FakeStations(), priors, sc.get("known_car", True), fakes.NOW)
        got = "ACCEPTED" if v.accepted else v.reason.value
        rows.append((sc["name"], sc["expected"], got, v.min_distance_m))
    return rows


def run(path: str | Path) -> list[tuple[str, str, str]]:
    return [(name, expected, got) for name, expected, got, _ in evaluate(path)]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m app.catch.verify_cli <scenarios.json>", file=sys.stderr)
        return 2
    rows = evaluate(args[0])
    width = max(len("scenario"), *(len(r[0]) for r in rows))
    print(f"{'scenario':<{width}} | {'expected':<14} | {'got':<14} | {'min_distance_m':>14} | ok")
    print(f"{'-' * width}-+-{'-' * 14}-+-{'-' * 14}-+-{'-' * 14}-+---")
    bad = 0
    for name, expected, got, dist in rows:
        ok = expected == got
        bad += not ok
        d = "-" if dist is None else f"{dist:.1f}"
        mark = "ok" if ok else "MISMATCH"
        print(f"{name:<{width}} | {expected:<14} | {got:<14} | {d:>14} | {mark}")
    print(f"\n{len(rows) - bad}/{len(rows)} scenarios match")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
