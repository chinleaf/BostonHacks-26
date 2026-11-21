"""Subway stations: the route->line mapping, the StationIndex, and the V3 fetch.

python -m app.feed.stations fetch    writes stations.json and migrations/101_stations_seed.sql

The index is pure (no network, DB or clock): it loads the committed stations.json.
Adjacency comes from each route's typical (typicality 1) route patterns: the representative
trip's platform stops in travel order, mapped to parents, consecutive pairs joined. Never from
a direction-0 stop list, which chains Red's Ashmont and Braintree branches into one line.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sys
import time
from collections import defaultdict, deque
from collections.abc import Iterable
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

from app.core.types import Line, Station

log = logging.getLogger(__name__)

ROUTE_LINES: dict[str, Line] = {
    "Red": Line.RED,
    "Orange": Line.ORANGE,
    "Blue": Line.BLUE,
    "Green-B": Line.GREEN,
    "Green-C": Line.GREEN,
    "Green-D": Line.GREEN,
    "Green-E": Line.GREEN,
    "Mattapan": Line.MATTAPAN,
}

FORMAT = "tdex-stations-v1"
DEFAULT_JSON = Path(__file__).with_name("stations.json")
SEED_SQL = Path(__file__).resolve().parents[2] / "migrations" / "101_stations_seed.sql"
EARTH_R_M = 6_371_008.8

# V3 vehicle_type: 0 light rail, 1 heavy rail. Used to keep a platform's fallback lines honest.
_VEHICLE_LINES = {
    0: {Line.GREEN.value, Line.MATTAPAN.value},
    1: {Line.RED.value, Line.ORANGE.value, Line.BLUE.value},
}


def line_for_route(route_id: str | None) -> Line | None:
    if route_id is None:
        return None
    return ROUTE_LINES.get(route_id)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R_M * math.asin(math.sqrt(a))


def edges_from_sequences(seqs: Iterable[list[str]], line: str) -> set[tuple[str, str, str]]:
    """Undirected edges (a, b, line), a < b, between consecutive parents of each sequence."""
    edges: set[tuple[str, str, str]] = set()
    for seq in seqs:
        for a, b in pairwise(seq):
            if a == b:
                continue
            lo, hi = sorted((a, b))
            edges.add((lo, hi, line))
    return edges


# --- index ---------------------------------------------------------------------------------


class StationIndexImpl:  # satisfies core.types.StationIndex
    def __init__(self, stations: list[dict], platforms: list[dict], edges: list) -> None:
        self._stations: dict[str, Station] = {}
        for s in stations:
            self._stations[s["stop_id"]] = Station(
                stop_id=s["stop_id"],
                name=s["name"],
                lat=float(s["lat"]),
                lon=float(s["lon"]),
                lines=frozenset(Line(x) for x in s["lines"]),
            )
        self._parent: dict[str, str] = {sid: sid for sid in self._stations}
        for p in platforms:
            if p["parent_stop_id"] not in self._stations:
                raise ValueError(
                    f"platform {p['stop_id']} has unknown parent {p['parent_stop_id']}"
                )
            self._parent[p["stop_id"]] = p["parent_stop_id"]
        self._adj: dict[str, set[str]] = defaultdict(set)
        for a, b, _line in edges:
            if a not in self._stations or b not in self._stations:
                raise ValueError(f"edge {a}-{b} names an unknown station")
            self._adj[a].add(b)
            self._adj[b].add(a)
        self._sorted_ids = sorted(self._stations)

    @classmethod
    def from_json(cls, path: Path = DEFAULT_JSON) -> StationIndexImpl:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("format") != FORMAT:
            raise ValueError(f"{path}: format {data.get('format')!r} != {FORMAT}")
        return cls(data["stations"], data["platforms"], data["edges"])

    def parent_of(self, stop_id: str) -> str | None:
        if not stop_id:
            return None
        return self._parent.get(stop_id)

    def nearest(self, lat: float, lon: float) -> Station | None:
        best: tuple[float, str] | None = None
        for sid in self._sorted_ids:  # sorted, so a tie keeps the lower stop_id
            s = self._stations[sid]
            d = haversine_m(lat, lon, s.lat, s.lon)
            if best is None or d < best[0]:
                best = (d, sid)
        return None if best is None else self._stations[best[1]]

    def neighbors(self, parent_stop_id: str, hops: int = 1) -> set[str]:
        seen = {parent_stop_id}
        frontier = deque([(parent_stop_id, 0)])
        while frontier:
            sid, depth = frontier.popleft()
            if depth >= hops:
                continue
            for nxt in self._adj.get(sid, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    frontier.append((nxt, depth + 1))
        return seen


# --- seed generation -------------------------------------------------------------------------


def seed_rows(data: dict) -> list[tuple]:
    """(stop_id, parent_stop_id, line, name, lat, lon) rows for the stations table."""
    by_id = {s["stop_id"]: s for s in data["stations"]}
    rows: list[tuple] = []
    for s in data["stations"]:
        for line in s["lines"]:
            rows.append((s["stop_id"], None, line, s["name"], s["lat"], s["lon"]))
    for p in data["platforms"]:
        parent = by_id[p["parent_stop_id"]]
        for line in p["lines"]:
            rows.append(
                (
                    p["stop_id"],
                    p["parent_stop_id"],
                    line,
                    parent["name"],
                    parent["lat"],
                    parent["lon"],
                )
            )
    rows.sort(key=lambda r: (r[0], r[2]))
    return rows


def _sql_text(value: str | None) -> str:
    return "null" if value is None else "'" + value.replace("'", "''") + "'"


def seed_sql(data: dict) -> str:
    rows = seed_rows(data)
    values = ",\n".join(
        f"  ({_sql_text(r[0])}, {_sql_text(r[1])}, {_sql_text(r[2])}, {_sql_text(r[3])}, "
        f"{r[4]!r}, {r[5]!r})"
        for r in rows
    )
    return (
        "-- Generated by `python -m app.feed.stations fetch` from app/feed/stations.json\n"
        f"-- (fetched_at {data['fetched_at']}, MBTA-Version {data['mbta_version']}).\n"
        "-- Do not edit. Once applied, data changes go in a new 1xx migration.\n"
        f"-- {len(data['stations'])} parent stations, {len(data['platforms'])} platforms, "
        f"{len(rows)} rows.\n"
        "insert into stations (stop_id, parent_stop_id, line, name, lat, lon) values\n"
        f"{values}\n"
        "on conflict (stop_id, line) do nothing;\n"
    )


def dump_json(data: dict) -> str:
    return json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


# --- fetch -----------------------------------------------------------------------------------


class FetchError(RuntimeError):
    pass


def _seed_already_applied(seed_path: Path) -> bool:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise FetchError("DATABASE_URL is not set: cannot check whether the seed is applied")
    import psycopg

    with psycopg.connect(url) as conn:
        if conn.execute("select to_regclass('schema_migrations')").fetchone()[0] is None:
            return False
        row = conn.execute(
            "select 1 from schema_migrations where filename = %s", (seed_path.name,)
        ).fetchone()
        return row is not None


def fetch(json_path: Path = DEFAULT_JSON, seed_path: Path = SEED_SQL) -> dict:
    import httpx

    from app.feed.stream import API_VERSION

    if _seed_already_applied(seed_path):
        raise FetchError(
            f"{seed_path.name} is already applied in this database: an applied migration is "
            "never edited. Put changed data in a new 1xx migration."
        )
    headers = {"MBTA-Version": API_VERSION}
    key = os.environ.get("MBTA_API_KEY", "").strip()
    if key:
        headers["x-api-key"] = key
    pause = 0.0 if key else 3.1

    stations: dict[str, dict] = {}
    child_parent: dict[str, str] = {}
    child_vtype: dict[str, int | None] = {}
    query_lines: dict[str, set[str]] = defaultdict(set)
    trip_lines: dict[str, set[str]] = defaultdict(set)
    edges: set[tuple[str, str, str]] = set()

    with httpx.Client(base_url="https://api-v3.mbta.com", headers=headers, timeout=30) as c:

        def get(path: str, params: dict | None = None) -> dict:
            log.info("GET %s %s", path, params or "")
            r = c.get(path, params=params)
            r.raise_for_status()
            if pause:
                time.sleep(pause)
            return r.json()

        for route, line_enum in ROUTE_LINES.items():
            line = line_enum.value
            d = get("/stops", {"filter[route]": route, "include": "child_stops"})
            parents = {s["id"] for s in d["data"]}
            for s in d["data"]:
                a = s["attributes"]
                st = stations.setdefault(
                    s["id"],
                    {
                        "stop_id": s["id"],
                        "name": a["name"],
                        "lat": a["latitude"],
                        "lon": a["longitude"],
                        "lines": set(),
                    },
                )
                st["lines"].add(line)
            kept = 0
            for ch in d.get("included", []):
                a = ch["attributes"]
                if a.get("location_type") != 0 or a.get("vehicle_type") not in (0, 1):
                    continue
                pid = ((ch.get("relationships") or {}).get("parent_station") or {}).get("data")
                if not pid or pid["id"] not in parents:
                    continue
                child_parent[ch["id"]] = pid["id"]
                child_vtype[ch["id"]] = a.get("vehicle_type")
                query_lines[ch["id"]].add(line)
                kept += 1

            patterns = get("/route_patterns", {"filter[route]": route})["data"]
            typical = [p for p in patterns if p["attributes"].get("typicality") == 1]
            seqs: list[list[str]] = []
            for p in typical:
                trip_id = p["relationships"]["representative_trip"]["data"]["id"]
                trip = get(f"/trips/{trip_id}", {"include": "stops"})["data"]
                seq: list[str] = []
                for ref in trip["relationships"]["stops"]["data"]:
                    sid = ref["id"]
                    parent = sid if sid in stations else child_parent.get(sid)
                    if parent is None:
                        raise FetchError(f"{route} trip {trip_id}: stop {sid} has no known parent")
                    if sid != parent:
                        trip_lines[sid].add(line)
                    seq.append(parent)
                seqs.append(seq)
            route_edges = edges_from_sequences(seqs, line)
            edges |= route_edges
            print(
                f"{route}: stations={len(parents)} platforms={kept} "
                f"patterns={len(typical)}/{len(patterns)} edges={len(route_edges)}"
            )

    platforms = []
    fallback = 0
    for sid in sorted(child_parent):
        lines = trip_lines.get(sid)
        if not lines:
            fallback += 1
            allowed = _VEHICLE_LINES.get(child_vtype[sid], set())
            lines = query_lines[sid] & allowed or query_lines[sid]
        platforms.append(
            {"stop_id": sid, "parent_stop_id": child_parent[sid], "lines": sorted(lines)}
        )
    data = {
        "format": FORMAT,
        "mbta_version": API_VERSION,
        "fetched_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "stations": [
            {**s, "lines": sorted(s["lines"])}
            for s in sorted(stations.values(), key=lambda s: s["stop_id"])
        ],
        "platforms": platforms,
        "edges": sorted([list(e) for e in edges]),
    }
    StationIndexImpl(data["stations"], data["platforms"], data["edges"])  # validates
    json_path.write_text(dump_json(data), encoding="utf-8", newline="\n")
    seed_path.write_text(seed_sql(data), encoding="utf-8", newline="\n")
    print(
        f"wrote {json_path.name}: stations={len(data['stations'])} "
        f"platforms={len(platforms)} (fallback lines: {fallback}) edges={len(data['edges'])}"
    )
    print(f"wrote {seed_path.name}: rows={len(seed_rows(data))}")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.feed.stations")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch")
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    try:
        fetch()
    except FetchError as exc:
        print(f"fetch refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
