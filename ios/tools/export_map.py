#!/usr/bin/env python3
"""Export the stations map bundle (contract/map_data.md) from the MBTA V3 API.

    MBTA_API_KEY=... python3 ios/tools/export_map.py --out ios/TDex/Map/Data/tdex_map.json

Standard library only. The key is optional (V3 allows a low keyless rate) and is never
printed. The output is generated, never hand-edited: to change it, rerun this script.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

API = "https://api-v3.mbta.com"
SOURCE = "MBTA V3 /stops and /shapes"

# MBTA route id -> contract Line value. Mattapan is excluded on purpose.
ROUTES: dict[str, str] = {
    "Red": "red",
    "Orange": "orange",
    "Blue": "blue",
    "Green-B": "green",
    "Green-C": "green",
    "Green-D": "green",
    "Green-E": "green",
}
LINE_ORDER = ["red", "orange", "blue", "green"]
TOLERANCE_M = 10.0
DECIMALS = 5
SIZE_TARGET = 500 * 1024


class ExportError(Exception):
    """The data would break contract/map_data.md; nothing is written."""


# --- fetching -----------------------------------------------------------------------------


def fetch(path: str, params: dict[str, str], api_key: str | None) -> dict:
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    headers = {"Accept": "application/vnd.api+json", "User-Agent": "tdex-export-map"}
    if api_key:
        headers["x-api-key"] = api_key
    for attempt in range(4):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=30
            ) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:  # keyless rate limit: back off and retry
                time.sleep(10 * (attempt + 1))
                continue
            raise
    raise ExportError(f"gave up on {path}")


def fetch_all(api_key: str | None) -> tuple[dict[str, dict], dict[str, dict]]:
    stops, shapes = {}, {}
    for route in ROUTES:
        stops[route] = fetch(
            "/stops", {"filter[route]": route, "include": "parent_station"}, api_key
        )
        shapes[route] = fetch("/shapes", {"filter[route]": route}, api_key)
    return stops, shapes


# --- stations -----------------------------------------------------------------------------


def _is_parent(resource: dict) -> bool:
    return resource.get("attributes", {}).get("location_type") == 1 and resource.get(
        "id", ""
    ).startswith("place-")


def _parent_of(stop: dict, included: dict[str, dict]) -> dict | None:
    """The stop itself if it is a parent station, else its parent from `included`."""
    if _is_parent(stop):
        return stop
    rel = (stop.get("relationships", {}).get("parent_station") or {}).get("data")
    if not rel:
        return None
    parent = included.get(rel["id"])
    return parent if parent and _is_parent(parent) else None


def build_stations(stops_by_route: dict[str, dict]) -> list[dict]:
    """One entry per parent station, merged across routes."""
    merged: dict[str, dict] = {}
    for route, doc in stops_by_route.items():
        line = ROUTES[route]
        included = {r["id"]: r for r in doc.get("included", [])}
        for stop in doc.get("data", []):
            parent = _parent_of(stop, included)
            if parent is None:
                raise ExportError(
                    f"{route}: stop {stop.get('id')} has no parent station"
                )
            attrs = parent["attributes"]
            entry = merged.setdefault(
                parent["id"],
                {
                    "id": parent["id"],
                    "name": attrs["name"],
                    "lines": set(),
                    "lat": round(attrs["latitude"], DECIMALS),
                    "lon": round(attrs["longitude"], DECIMALS),
                },
            )
            entry["lines"].add(line)
    out = []
    for entry in sorted(merged.values(), key=lambda e: e["id"]):
        entry["lines"] = [ln for ln in LINE_ORDER if ln in entry["lines"]]
        out.append(entry)
    return out


# --- polylines ----------------------------------------------------------------------------


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """Google encoded polyline -> [(lat, lon)]."""
    points: list[tuple[float, float]] = []
    index = lat = lon = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append((lat / 1e5, lon / 1e5))
    return points


def _to_xy(p: tuple[float, float], lat0: float) -> tuple[float, float]:
    # Equirectangular metres: plenty accurate across Greater Boston.
    r = 6_371_000.0
    return (
        math.radians(p[1]) * r * math.cos(math.radians(lat0)),
        math.radians(p[0]) * r,
    )


def _seg_dist(p, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def simplify(points: list[tuple[float, float]], tolerance_m: float = TOLERANCE_M):
    """Douglas-Peucker in metres. Always keeps the first and last point."""
    if len(points) < 3:
        return list(points)
    lat0 = sum(p[0] for p in points) / len(points)
    xy = [_to_xy(p, lat0) for p in points]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        best, idx = -1.0, -1
        for k in range(i + 1, j):
            d = _seg_dist(xy[k], xy[i], xy[j])
            if d > best:
                best, idx = d, k
        if idx != -1 and best > tolerance_m:
            keep[idx] = True
            stack.append((i, idx))
            stack.append((idx, j))
    return [p for p, k in zip(points, keep, strict=True) if k]


def _round_path(points) -> list[list[float]]:
    out: list[list[float]] = []
    for lat, lon in points:
        pt = [round(lat, DECIMALS), round(lon, DECIMALS)]
        if not out or out[-1] != pt:  # drop consecutive duplicates created by rounding
            out.append(pt)
    return out


def build_lines(shapes_by_route: dict[str, dict]) -> list[dict]:
    paths: dict[str, list] = {ln: [] for ln in LINE_ORDER}
    seen: dict[str, set] = {ln: set() for ln in LINE_ORDER}
    for route, doc in shapes_by_route.items():
        line = ROUTES[route]
        for shape in doc.get("data", []):
            encoded = shape.get("attributes", {}).get("polyline")
            if not encoded:
                continue
            path = _round_path(simplify(decode_polyline(encoded)))
            if len(path) < 2:
                continue
            key = json.dumps(path)
            rev = json.dumps(path[::-1])
            if (
                key in seen[line] or rev in seen[line]
            ):  # exact duplicates, either direction
                continue
            seen[line].add(key)
            paths[line].append(path)
    return [{"line": ln, "paths": paths[ln]} for ln in LINE_ORDER]


# --- output -------------------------------------------------------------------------------


def build_bundle(stops_by_route, shapes_by_route, now: datetime) -> dict:
    bundle = {
        "generated_at": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": SOURCE,
        "stations": build_stations(stops_by_route),
        "lines": build_lines(shapes_by_route),
    }
    validate(bundle)
    return bundle


def validate(bundle: dict) -> None:
    if not bundle["stations"]:
        raise ExportError("no stations")
    for s in bundle["stations"]:
        if not s["lines"]:
            raise ExportError(f"station {s['id']} has no lines")
        if not set(s["lines"]) <= set(LINE_ORDER):
            raise ExportError(f"station {s['id']} has an unknown line {s['lines']}")
    names = [ln["line"] for ln in bundle["lines"]]
    if len(names) != len(set(names)):
        raise ExportError("a line appears twice")
    for ln in bundle["lines"]:
        if not ln["paths"]:
            raise ExportError(f"line {ln['line']} has no paths")


def dumps(bundle: dict) -> str:
    return json.dumps(bundle, separators=(",", ":"), ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="path of tdex_map.json to write")
    args = ap.parse_args(argv)

    stops, shapes = fetch_all(os.environ.get("MBTA_API_KEY") or None)
    try:
        bundle = build_bundle(stops, shapes, datetime.now(UTC))
    except ExportError as e:
        print(f"refusing to write {args.out}: {e}", file=sys.stderr)
        return 1
    text = dumps(bundle)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)

    size = len(text.encode("utf-8"))
    print(f"wrote {args.out}: {size} bytes ({size / 1024:.1f} KB)")
    for ln in LINE_ORDER:
        n = sum(1 for s in bundle["stations"] if ln in s["lines"])
        pts = sum(
            len(p)
            for line in bundle["lines"]
            if line["line"] == ln
            for p in line["paths"]
        )
        npaths = next(
            len(line["paths"]) for line in bundle["lines"] if line["line"] == ln
        )
        print(f"  {ln:<7} stations {n:>3}  paths {npaths:>3}  points {pts:>5}")
    print(f"  total   stations {len(bundle['stations']):>3}")
    if size > SIZE_TARGET:
        print(f"WARNING: over the {SIZE_TARGET // 1024} KB target", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
