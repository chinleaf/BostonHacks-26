from __future__ import annotations

import json
import re
from pathlib import Path

import psycopg

from app.core.types import Line
from app.feed.stations import (
    DEFAULT_JSON,
    FORMAT,
    StationIndexImpl,
    edges_from_sequences,
    seed_rows,
)

SCENARIOS = Path(__file__).resolve().parents[1] / "fixtures" / "feed" / "SCENARIOS.md"
TERMINAL_TRACKS = [
    "Alewife-01",
    "Alewife-02",
    "Braintree-01",
    "Forest Hills-01",
    "Oak Grove-01",
    "Oak Grove-02",
    "Union Square-01",
    "Union Square-02",
]


def st(stop_id: str, lat: float, lon: float, lines=("red",), name: str | None = None) -> dict:
    return {
        "stop_id": stop_id,
        "name": name or stop_id,
        "lat": lat,
        "lon": lon,
        "lines": list(lines),
    }


def index(tmp_path: Path, stations=(), platforms=(), edges=()) -> StationIndexImpl:
    path = tmp_path / "stations.json"
    data = {
        "format": FORMAT,
        "mbta_version": "test",
        "fetched_at": "2026-11-21T00:00:00+00:00",
        "stations": list(stations),
        "platforms": list(platforms),
        "edges": [list(e) for e in edges],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return StationIndexImpl.from_json(path)


# --- synthetic ------------------------------------------------------------------------------


def test_platform_resolves_to_parent(tmp_path):
    idx = index(
        tmp_path,
        stations=[st("place-pktrm", 42.35639, -71.0624, ("green", "red"))],
        platforms=[
            {"stop_id": "70075", "parent_stop_id": "place-pktrm", "lines": ["red"]},
            {"stop_id": "70076", "parent_stop_id": "place-pktrm", "lines": ["red"]},
        ],
    )
    assert idx.parent_of("70075") == "place-pktrm"
    assert idx.parent_of("70075") == idx.parent_of("70076")  # "same station"


def test_parent_and_unknown(tmp_path):
    idx = index(
        tmp_path,
        stations=[st("place-pktrm", 42.35639, -71.0624)],
        platforms=[{"stop_id": "70075", "parent_stop_id": "place-pktrm", "lines": ["red"]}],
    )
    assert idx.parent_of("place-pktrm") == "place-pktrm"
    assert idx.parent_of("nope") is None
    assert idx.parent_of("") is None
    assert idx.parent_of("70075 ") is None  # exact match only


def test_nearest_synthetic(tmp_path):
    km_lat = 1 / 111.2  # ~1 km of latitude, in degrees
    line = index(
        tmp_path,
        stations=[
            st("S1", 42.0, -71.0),
            st("S2", 42.0 + km_lat, -71.0, ("green", "red")),
            st("S3", 42.0 + 2 * km_lat, -71.0),
        ],
    )
    got = line.nearest(42.0 + km_lat + 0.0009, -71.0)  # ~100 m north of S2
    assert got.stop_id == "S2"
    assert got.lines == frozenset({Line.GREEN, Line.RED})
    assert all(isinstance(x, Line) for x in got.lines)
    assert line.nearest(42.0 + 5 * km_lat, -71.0).stop_id == "S3"  # beyond the end
    # At 42 N a degree of longitude is ~0.74 of a degree of latitude: E (0.012 deg lon,
    # ~0.99 km) is truly nearer than N (0.0095 deg lat, ~1.06 km), though "further" in degrees.
    sub = tmp_path / "ew"
    sub.mkdir()
    ew = index(sub, stations=[st("E", 42.0, -71.0 + 0.012), st("N", 42.0 + 0.0095, -71.0)])
    assert ew.nearest(42.0, -71.0).stop_id == "E"
    empty = tmp_path / "empty"
    empty.mkdir()
    assert index(empty).nearest(42.0, -71.0) is None


SEQS = [["A", "B", "J", "X1", "X2"], ["A", "B", "J", "Y1", "Y2"]]


def test_neighbors_branch_synthetic(tmp_path):
    names = ["A", "B", "J", "X1", "X2", "Y1", "Y2"]
    edges = edges_from_sequences(SEQS, "red")
    idx = index(tmp_path, stations=[st(n, 42.0, -71.0) for n in names], edges=sorted(edges))
    assert idx.neighbors("J", 1) == {"J", "B", "X1", "Y1"}
    assert idx.neighbors("X1", 2) == {"X1", "J", "X2", "B", "Y1"}
    assert "Y1" not in idx.neighbors("X2", 2)
    assert idx.neighbors("J", 0) == {"J"}
    assert idx.neighbors("?", 1) == {"?"}


# --- real data (stations.json) ------------------------------------------------------------------


BRANCH_POINTS = {
    "place-jfk": {"place-jfk", "place-andrw", "place-shmnl", "place-nqncy"},
    "place-asmnl": {"place-asmnl", "place-smmnl", "place-cedgr"},
    "place-kencl": {"place-kencl", "place-hymnl", "place-bland", "place-smary", "place-fenwy"},
    "place-coecl": {"place-coecl", "place-armnl", "place-hymnl", "place-prmnl"},
    "place-lech": {"place-lech", "place-spmnl", "place-unsqu", "place-esomr"},
}


def test_real_data_branch_points():
    idx = StationIndexImpl.from_json()
    for station, expected in BRANCH_POINTS.items():
        assert idx.neighbors(station, 1) == expected, station
    assert "place-nqncy" not in idx.neighbors("place-asmnl", 2)
    assert "place-asmnl" not in idx.neighbors("place-nqncy", 2)


def test_real_data_scenarios():
    text = SCENARIOS.read_text(encoding="utf-8")
    m = re.search(r"```json\s*\n(.*?)\n```", text, re.DOTALL)
    assert m, "SCENARIOS.md has no ```json block"
    facts = json.loads(m.group(1))
    assert len(facts) >= 5
    idx = StationIndexImpl.from_json()
    for f in facts:
        assert idx.parent_of(f["stop_id"]) == f["parent_station_id"], f["id"]


def test_real_data_terminal_tracks():
    idx = StationIndexImpl.from_json()
    assert idx.parent_of("Alewife-01") == "place-alfcl"
    for track in TERMINAL_TRACKS:
        assert idx.parent_of(track) is not None, track


SEED_SQL = Path(__file__).resolve().parents[2] / "migrations" / "101_stations_seed.sql"
_STATION_COLS = "stop_id, parent_stop_id, line, name, lat, lon"


def seeded_station_rows(test_db_url: str) -> list[tuple]:
    """Rows migration 101 produces, built in a transaction that is always rolled back.

    The shared test DB's stations table can't be trusted: D's read fixtures truncate it and
    seed their own rows, and migrate never re-applies 101. So apply 101's SQL to an empty
    table, read it back, and roll back, leaving whatever was there untouched.
    """
    # autocommit off; force_rollback undoes the truncate and the seed on the way out
    with psycopg.connect(test_db_url) as conn, conn.transaction(force_rollback=True):
        conn.execute("truncate stations")
        conn.execute(SEED_SQL.read_text(encoding="utf-8"))
        return conn.execute("select stop_id, parent_stop_id, line, name from stations").fetchall()


def assert_seed_matches(test_db_url: str, data: dict) -> None:
    expected = {r[:4] for r in seed_rows(data)}
    rows = seeded_station_rows(test_db_url)
    assert len(rows) == len(seed_rows(data))
    assert set(rows) == expected


def test_seed_matches_json(test_db_url):
    assert_seed_matches(test_db_url, json.loads(DEFAULT_JSON.read_text(encoding="utf-8")))


def test_seed_check_ignores_table_contents(test_db_url):
    """Regression (A4b): the check passes whatever other tests left in stations, and leaves it."""
    with psycopg.connect(test_db_url, autocommit=True) as conn:
        before = conn.execute(f"select {_STATION_COLS} from stations").fetchall()
        try:
            conn.execute("truncate stations")
            conn.execute(
                f"insert into stations ({_STATION_COLS}) values ('x', null, 'red', 'X', 0, 0)"
            )
            assert_seed_matches(test_db_url, json.loads(DEFAULT_JSON.read_text(encoding="utf-8")))
            after = conn.execute(f"select {_STATION_COLS} from stations").fetchall()
            assert after == [("x", None, "red", "X", 0.0, 0.0)]  # rolled back, not left seeded
        finally:
            conn.execute("truncate stations")
            with conn.cursor() as cur:
                cur.executemany(
                    f"insert into stations ({_STATION_COLS}) values (%s, %s, %s, %s, %s, %s)",
                    before,
                )
