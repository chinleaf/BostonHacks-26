from __future__ import annotations

import asyncio
import gzip
import json
import random
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest

from app.feed import fixture
from app.feed.fixture import FixtureFeed, export, import_rows, load, load_rows, write_file
from app.feed.reader import LiveFeed
from app.feed.stream import ObsRow
from app.feed.writer import write_rows

T = datetime(2026, 11, 23, 14, 0, 0, tzinfo=UTC)
M = timedelta(minutes=1)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "feed"
REAL = FIXTURES / "obs_20261121_21.jsonl.gz"
SCENARIOS = FIXTURES / "SCENARIOS.md"
START = datetime(2026, 11, 21, 21, 2, 0, tzinfo=UTC)
END = datetime(2026, 11, 21, 21, 42, 0, tzinfo=UTC)
T_PRIME = START + timedelta(minutes=20)


def obs(
    vid: str,
    ts: datetime,
    labels: list[str],
    trip: str | None = "t1",
    stop: str | None = "70075",
    route: str = "Red",
    lat: float = 42.35,
) -> list[ObsRow]:
    return [
        ObsRow(
            ts=ts,
            car_label=lab,
            vehicle_id=vid,
            trip_id=trip,
            route_id=route,
            stop_id=stop,
            current_status="STOPPED_AT",
            lat=lat,
            lon=-71.06,
        )
        for lab in labels
    ]


def sort_rows(rows: list[ObsRow]) -> list[ObsRow]:
    return sorted(rows, key=lambda r: (r.ts, r.vehicle_id, r.car_label))


def twelve_rows() -> list[ObsRow]:
    return (
        obs("V1", T - 9 * M, ["1712", "1713"])
        + obs("V1", T - 6 * M, ["1712", "1713"], stop=None)
        + obs("B-1", T - 8 * M, ["0712", "0713"], route="Blue", trip=None)
        + obs("B-1", T - 4 * M, ["0712", "0713"], route="Blue", trip=None, lat=42.36123)
        + obs("G-1", T - 7 * M, ["3692", "3802"], route="Green-E")
        + obs("G-1", T - 2 * M, ["3692", "3802"], route="Green-E", stop="70506")
    )


# --- synthetic: export / load / import ---------------------------------------------------


@pytest.mark.asyncio
async def test_export_roundtrip_exact(conn, test_db_url, tmp_path):
    rows = twelve_rows()
    assert len(rows) == 12
    await write_rows(conn, rows)
    path = tmp_path / "f.jsonl.gz"
    assert export(T - 30 * M, T, path, test_db_url) == 12
    got = load_rows(path)
    assert got == sort_rows(rows)
    assert any(r.stop_id is None for r in got)
    assert any(r.trip_id is None for r in got)
    assert "0712" in {r.car_label for r in got}


@pytest.mark.asyncio
async def test_export_window_half_open(conn, test_db_url, tmp_path):
    start, end = T - 10 * M, T
    await write_rows(conn, obs("V1", start, ["a"]))
    await write_rows(conn, obs("V1", T - 5 * M, ["a"]))
    await write_rows(conn, obs("V1", end, ["a"]))
    path = tmp_path / "f.jsonl.gz"
    assert export(start, end, path, test_db_url) == 2
    assert [r.ts for r in load_rows(path)] == [start, T - 5 * M]
    with gzip.open(path, "rt", encoding="utf-8") as f:
        assert json.loads(f.readline())["rows"] == 2


@pytest.mark.asyncio
async def test_export_deterministic_bytes(conn, test_db_url, tmp_path):
    await write_rows(conn, twelve_rows())
    a, b = tmp_path / "a.jsonl.gz", tmp_path / "b.jsonl.gz"
    export(T - 30 * M, T, a, test_db_url)
    await asyncio.sleep(1.1)
    export(T - 30 * M, T, b, test_db_url)
    data = a.read_bytes()
    assert data == b.read_bytes()
    assert data[4:8] == b"\x00\x00\x00\x00"  # gzip mtime


def test_load_rejects_bad_header(tmp_path):
    path = tmp_path / "bad.jsonl.gz"
    write_file(T - 10 * M, T, obs("V1", T - M, ["a", "b"]), path)
    with gzip.open(path, "rt", encoding="utf-8") as f:
        lines = f.read().splitlines()
    header = json.loads(lines[0])
    header["rows"] = 99
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("\n".join([json.dumps(header), *lines[1:]]) + "\n")
    with pytest.raises(ValueError, match="rows"):
        load_rows(path)


def test_import_refuses_non_test_db(monkeypatch, tmp_path):
    path = tmp_path / "f.jsonl.gz"
    write_file(T - 10 * M, T, obs("V1", T - M, ["a"]), path)
    calls: list[tuple] = []

    def fake_connect(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("connect must not be called")

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    with pytest.raises(SystemExit):
        import_rows(path, "postgresql://tdex:tdex@localhost:5432/tdex")
    assert calls == []


@pytest.mark.asyncio
async def test_import_roundtrip_counts(conn, test_db_url, tmp_path):
    await write_rows(conn, twelve_rows())
    path = tmp_path / "f.jsonl.gz"
    export(T - 30 * M, T, path, test_db_url)
    await conn.execute("truncate car_observations")
    assert import_rows(path, test_db_url) == 12
    cur = await conn.execute("select count(*) from car_observations")
    assert (await cur.fetchone())[0] == 12
    assert import_rows(path, test_db_url) == 0


# --- synthetic: FixtureFeed ---------------------------------------------------------------


def test_fixturefeed_never_sees_future(tmp_path):
    path = tmp_path / "f.jsonl.gz"
    write_file(T - 30 * M, T + 30 * M, obs("V9", T - M, ["x"]) + obs("V9", T + M, ["x"]), path)
    got = FixtureFeed(path, T).trains_with_car("x", T - 10 * M)
    assert [o.ts for o in got] == [T - M]


def test_fixturefeed_whole_train_same_trip_only(tmp_path):
    path = tmp_path / "f.jsonl.gz"
    rows = (
        obs("V9", T - 8 * M, ["x", "y"], trip="t1")
        + obs("V9", T - 5 * M, ["x", "y"], trip="t1")
        + obs("V9", T - 3 * M, ["y"], trip="t2")
    )
    write_file(T - 30 * M, T, rows, path)
    got = FixtureFeed(path, T).trains_with_car("x", T - 10 * M)
    assert [o.ts for o in got] == [T - 8 * M, T - 5 * M]


def test_fixturefeed_protocol(tmp_path):
    path = tmp_path / "f.jsonl.gz"
    write_file(T - 30 * M, T, obs("V9", T - M, ["x"]), path)
    f = FixtureFeed(path, T)
    assert f.now() == T
    assert f.snapshot_age_s() == 0.0
    assert f.is_replay() is True


def synthetic_hour() -> list[ObsRow]:
    """3+ trains, one None trip, car "2" moving V1 -> V3, a row exactly at since."""
    return (
        obs("V3", T - 30 * M, ["5", "6"], trip="c")  # exactly at since = T - 30 min
        + obs("V1", T - 25 * M, ["1", "10", "2", "9"], trip="a")
        + obs("V1", T - 20 * M, ["1", "10", "2", "9"], trip="a", stop="70077")
        + obs("V2", T - 15 * M, ["3", "4"], trip=None, route="Orange")
        + obs("V3", T - 12 * M, ["5", "6"], trip="c", stop="70079")
        + obs("V1", T - 10 * M, ["1", "10", "9"], trip="a", stop="70079")
        + obs("V3", T - 8 * M, ["2", "5", "6"], trip="c", stop="70081")
        + obs("V2", T - 5 * M, ["3", "4"], trip=None, route="Orange", stop=None)
        + obs("V1", T - 40 * M, ["1", "10", "2", "9"], trip="a")  # before since
    )


@pytest.mark.asyncio
async def test_fixturefeed_matches_livefeed(conn, test_db_url, tmp_path):
    rows = synthetic_hour()
    await write_rows(conn, rows)
    path = tmp_path / "f.jsonl.gz"
    write_file(T - 60 * M, T, rows, path)
    fx = FixtureFeed(path, T)
    live = LiveFeed(None, test_db_url, clock=lambda: T)
    since = T - 30 * M
    try:
        labels = sorted({r.car_label for r in rows})
        for label in labels:
            got = fx.trains_with_car(label, since)
            assert got == live.trains_with_car(label, since), label
            assert got, label
        for train in sorted({(r.vehicle_id, r.trip_id) for r in rows}, key=str):
            assert fx.train_history(*train, since) == live.train_history(*train, since), train
    finally:
        live.close()


# --- real hour (obs_20261121_21) ----------------------------------------------------------


def scenario_facts() -> list[dict]:
    text = SCENARIOS.read_text(encoding="utf-8")
    m = re.search(r"```json\s*\n(.*?)\n```", text, re.DOTALL)
    assert m, "SCENARIOS.md has no ```json block"
    facts = json.loads(m.group(1))
    for f in facts:
        f["_ts"] = datetime.fromisoformat(f["ts"]).astimezone(UTC)
    return facts


def matches(o, f) -> bool:
    return (
        o.ts == f["_ts"]
        and o.vehicle_id == f["vehicle_id"]
        and o.trip_id == f["trip_id"]
        and o.route_id == f["route_id"]
        and o.stop_id == f["stop_id"]
        and o.current_status == f["current_status"]
        and o.lat == f["lat"]
        and o.lon == f["lon"]
        and f["car_label"] in o.car_labels
    )


def test_fixture_header_and_size():
    header, rows = fixture.read_file(REAL)
    assert header["format"] == "tdex-obs-v1"
    assert datetime.fromisoformat(header["start"]) == START
    assert datetime.fromisoformat(header["end"]) == END
    assert header["rows"] == len(rows)
    assert all(START <= r.ts < END for r in rows)
    assert REAL.stat().st_size < 10 * 1024 * 1024


def test_scenarios_match_fixture():
    observations = load(REAL)
    for f in scenario_facts():
        hits = [o for o in observations if matches(o, f)]
        assert len(hits) == 1, f["id"]


def test_scenarios_cover_required_kinds():
    facts = scenario_facts()
    assert len(facts) >= 5
    two = [f for f in facts if f["kind"] == "two_stations"]
    assert len(two) == 2
    a, b = sorted(two, key=lambda f: f["_ts"])
    assert a["car_label"] == b["car_label"] and a["trip_id"] == b["trip_id"]
    assert a["trip_id"] is not None
    assert a["parent_station_id"] != b["parent_station_id"]
    assert (b["_ts"] - a["_ts"]).total_seconds() >= 360
    same = [f for f in facts if f["kind"] == "same_train"]
    assert len(same) == 2
    c, d = same
    assert c["car_label"] != d["car_label"]
    assert (c["vehicle_id"], c["trip_id"], c["_ts"]) == (d["vehicle_id"], d["trip_id"], d["_ts"])
    assert c["trip_id"] is not None
    green = [f for f in facts if f["kind"] == "green"]
    assert green and all(f["route_id"].startswith("Green-") for f in green)
    assert all(f["current_status"] == "STOPPED_AT" for f in facts)


def test_scenarios_visible_through_fixturefeed():
    for f in scenario_facts():
        feed = FixtureFeed(REAL, at=f["_ts"])
        got = feed.trains_with_car(f["car_label"], f["_ts"] - 10 * M)
        assert any(matches(o, f) for o in got), f["id"]


@pytest.mark.asyncio
async def test_real_hour_fixture_matches_db(conn, test_db_url):
    assert import_rows(REAL, test_db_url) == fixture.read_file(REAL)[0]["rows"]
    window = T_PRIME - 5 * M
    seen = sorted({c for o in load(REAL) if window <= o.ts <= T_PRIME for c in o.car_labels})
    labels = random.Random(23).sample(seen, 20)
    fx = FixtureFeed(REAL, T_PRIME)
    live = LiveFeed(None, test_db_url, clock=lambda: T_PRIME)
    try:
        for label in labels:
            want = [o for o in live.trains_with_car(label, window) if o.ts <= T_PRIME]
            assert fx.trains_with_car(label, window) == want, label
    finally:
        live.close()


@pytest.mark.asyncio
async def test_snapshot_window_matches_db(conn, test_db_url):
    import_rows(REAL, test_db_url)
    lo = T_PRIME - timedelta(seconds=60)
    from_file = {
        (c, o.vehicle_id) for o in load(REAL) if lo <= o.ts <= T_PRIME for c in o.car_labels
    }
    cur = await conn.execute(
        "select distinct car_label, vehicle_id from car_observations where ts >= %s and ts <= %s",
        (lo, T_PRIME),
    )
    from_db = {tuple(r) for r in await cur.fetchall()}
    assert from_file and from_file == from_db
