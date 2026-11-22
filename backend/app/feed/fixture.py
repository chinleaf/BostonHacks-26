"""Recorded observation fixtures (format tdex-obs-v1) and FixtureFeed, a replay FeedReader.

File: gzip JSON Lines, UTF-8. Line 1 is the header
  {"format": "tdex-obs-v1", "start": iso, "end": iso, "rows": N}   (window [start, end))
and every other line is one car_observations row keyed by its column names, sorted by
(ts, vehicle_id, car_label). gzip mtime=0 and sorted compact JSON, so the same window always
produces byte-identical files.

ReplayFeed (A7): the time-shifted demo replay. CLI: python -m app.feed.fixture
export|import|summary|prepare-replay ...  Never prints conninfo; database names only.
"""

from __future__ import annotations

import argparse
import bisect
import dataclasses
import gzip
import importlib.util
import json
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.core.types import TrainObservation
from app.feed.reader import utc_now
from app.feed.stream import ObsRow
from app.feed.writer import _INSERT as INSERT_SQL

FORMAT = "tdex-obs-v1"
COLUMNS = (
    "ts",
    "car_label",
    "vehicle_id",
    "trip_id",
    "route_id",
    "stop_id",
    "current_status",
    "lat",
    "lon",
)
IMPORT_BATCH = 5000
SIZE_WARN_BYTES = 10 * 1024 * 1024
IMPORT_DB_SUFFIXES = ("_test", "_replay")
REPLAY_DB_SUFFIX = "_replay"
BACKEND = Path(__file__).resolve().parents[2]
DEFAULT_REPLAY_FIXTURE = BACKEND / "tests" / "fixtures" / "feed" / "obs_20261121_21.jsonl.gz"
SNAPSHOT_WINDOW = timedelta(seconds=60)

_SELECT = f"""
select {", ".join(COLUMNS)}
from car_observations
where ts >= %s and ts < %s
order by ts, vehicle_id, car_label
"""

Train = tuple[str, str | None]  # (vehicle_id, trip_id)


def _aware(dt: datetime, name: str) -> datetime:
    if dt.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return dt.astimezone(UTC)


def _dumps(obj: dict) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)


def _row_dict(r: ObsRow) -> dict:
    return {
        "ts": r.ts.astimezone(UTC).isoformat(),
        "car_label": r.car_label,
        "vehicle_id": r.vehicle_id,
        "trip_id": r.trip_id,
        "route_id": r.route_id,
        "stop_id": r.stop_id,
        "current_status": r.current_status,
        "lat": r.lat,
        "lon": r.lon,
    }


def _db_name(conninfo: str) -> str | None:
    return conninfo_to_dict(conninfo).get("dbname")


def _conninfo(conninfo: str | None) -> str:
    value = conninfo or os.environ.get("DATABASE_URL", "").strip()
    if not value:
        raise SystemExit("DATABASE_URL is not set; pass --database-url")
    return value


# --- export / load ----------------------------------------------------------------------


def write_file(start: datetime, end: datetime, rows: list[ObsRow], path: Path) -> None:
    rows = sorted(rows, key=lambda r: (r.ts, r.vehicle_id, r.car_label))
    header = {
        "format": FORMAT,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "rows": len(rows),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        gz.write((_dumps(header) + "\n").encode("utf-8"))
        for r in rows:
            gz.write((_dumps(_row_dict(r)) + "\n").encode("utf-8"))
    os.replace(tmp, path)


def export(start: datetime, end: datetime, path: Path, conninfo: str | None = None) -> int:
    """Write car_observations in [start, end) to path. Read-only. Returns the row count."""
    start = _aware(start, "start")
    end = _aware(end, "end")
    with psycopg.connect(_conninfo(conninfo)) as conn:
        conn.read_only = True
        fetched = conn.execute(_SELECT, (start, end)).fetchall()
    rows = [ObsRow(*r) for r in fetched]
    write_file(start, end, rows, path)
    return len(rows)


def read_file(path: Path) -> tuple[dict, list[ObsRow]]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        first = f.readline()
        if not first:
            raise ValueError(f"{path.name}: empty file, no header")
        header = json.loads(first)
        if header.get("format") != FORMAT:
            raise ValueError(f"{path.name}: header format {header.get('format')!r} != {FORMAT}")
        rows: list[ObsRow] = []
        for line in f:
            if not line.strip():
                continue
            d = json.loads(line)
            rows.append(
                ObsRow(
                    ts=datetime.fromisoformat(d["ts"]).astimezone(UTC),
                    car_label=d["car_label"],
                    vehicle_id=d["vehicle_id"],
                    trip_id=d["trip_id"],
                    route_id=d["route_id"],
                    stop_id=d["stop_id"],
                    current_status=d["current_status"],
                    lat=d["lat"],
                    lon=d["lon"],
                )
            )
    if header.get("rows") != len(rows):
        raise ValueError(f"{path.name}: header rows={header.get('rows')} but file has {len(rows)}")
    return header, rows


def load_rows(path: Path) -> list[ObsRow]:
    return read_file(path)[1]


def group_rows(rows: list[ObsRow]) -> list[TrainObservation]:
    """Same grouping as LiveFeed's SQL: one observation per
    (ts, vehicle_id, trip_id, route_id, stop_id, current_status, lat, lon)."""
    groups: dict[tuple, list[str]] = defaultdict(list)
    for r in rows:
        key = (r.ts, r.vehicle_id, r.trip_id, r.route_id, r.stop_id, r.current_status, r.lat, r.lon)
        groups[key].append(r.car_label)
    out = [
        TrainObservation(
            ts=k[0],
            vehicle_id=k[1],
            trip_id=k[2],
            route_id=k[3],
            stop_id=k[4],
            current_status=k[5],
            lat=k[6],
            lon=k[7],
            car_labels=tuple(sorted(labels)),
        )
        for k, labels in groups.items()
    ]
    out.sort(key=lambda o: (o.ts, o.vehicle_id))
    return out


def load(path: Path) -> list[TrainObservation]:
    return group_rows(load_rows(path))


# --- import ------------------------------------------------------------------------------


def import_rows(path: Path, conninfo: str) -> int:
    """Insert the file's rows into a *_test or *_replay database. Returns rows inserted."""
    name = _db_name(conninfo)
    if not name or not name.endswith(IMPORT_DB_SUFFIXES):
        raise SystemExit(
            f"refusing to import into database {name!r}: name must end in _test or _replay "
            "(single-writer invariant: replayed rows never go into the real history)"
        )
    rows = load_rows(path)
    inserted = 0
    with psycopg.connect(conninfo, autocommit=True) as conn:
        actual = conn.execute("select current_database()").fetchone()[0]
        if actual != name:
            raise SystemExit(f"refusing to import: connected to {actual!r}, expected {name!r}")
        with conn.cursor() as cur:
            for i in range(0, len(rows), IMPORT_BATCH):
                batch = rows[i : i + IMPORT_BATCH]
                params = tuple([getattr(r, c) for r in batch] for c in COLUMNS)
                cur.execute(INSERT_SQL, params)
                inserted += cur.rowcount
    return inserted


# --- FixtureFeed -------------------------------------------------------------------------


class FixtureFeed:  # implements app.core.types.FeedReader
    """Replays a fixture on a frozen clock. Same answers as LiveFeed for the same data,
    plus: never returns an observation with ts > at."""

    def __init__(self, path: Path, at: datetime) -> None:
        self._at = _aware(at, "at")
        self._by_train: dict[Train, list[TrainObservation]] = defaultdict(list)
        self._by_car: dict[str, list[tuple[datetime, Train]]] = defaultdict(list)
        for obs in load(path):
            train = (obs.vehicle_id, obs.trip_id)
            self._by_train[train].append(obs)
            for car in obs.car_labels:
                self._by_car[car].append((obs.ts, train))

    def now(self) -> datetime:
        return self._at

    def snapshot_age_s(self) -> float:
        return 0.0

    def is_replay(self) -> bool:
        return True

    def trains_with_car(self, car_label: str, since: datetime) -> list[TrainObservation]:
        trains = {train for ts, train in self._by_car.get(car_label, ()) if since <= ts <= self._at}
        return self._history(trains, since)

    def train_history(
        self, vehicle_id: str, trip_id: str | None, since: datetime
    ) -> list[TrainObservation]:
        return self._history({(vehicle_id, trip_id)}, since)

    def _history(self, trains: set[Train], since: datetime) -> list[TrainObservation]:
        out = [
            obs
            for train in trains
            for obs in self._by_train.get(train, ())
            if since <= obs.ts <= self._at
        ]
        out.sort(key=lambda o: (o.ts, o.vehicle_id))
        return out


# --- ReplayFeed (A7) -----------------------------------------------------------------------


class _ReplaySnapshot:
    """What /health reads through getattr(feed, "snapshot"): the fixture-time last minute."""

    def __init__(self, feed: ReplayFeed) -> None:
        self._feed = feed

    def counts(self) -> tuple[int, int]:
        f = self._feed
        rec = f.recorded_now()
        lo = bisect.bisect_right(f._ts, rec - SNAPSHOT_WINDOW)
        hi = bisect.bisect_right(f._ts, rec)
        window = f._obs[lo:hi]
        return len({o.vehicle_id for o in window}), len({c for o in window for c in o.car_labels})

    @property
    def last_event_at(self) -> datetime | None:
        f = self._feed
        i = bisect.bisect_right(f._ts, f.recorded_now())
        return f._ts[i - 1] + f.offset if i else None


class ReplayFeed:  # implements app.core.types.FeedReader
    """The recorded window played as if it were happening now, at real speed.

    now() is real UTC (wall()). Every recorded observation is shifted by
    offset = wall() at construction - replay_at, so B's, D's and C's real-time logic (a phone's
    real fix_ts, B's 60 s future limit) works unchanged. Internally it answers in fixture time:
    recorded_now() = wall() - offset. Nothing returned is ever later than now().
    """

    def __init__(
        self, path: Path, replay_at: datetime, wall: Callable[[], datetime] = utc_now
    ) -> None:
        header, rows = read_file(path)
        self._start = datetime.fromisoformat(header["start"]).astimezone(UTC)
        self._end = datetime.fromisoformat(header["end"]).astimezone(UTC)
        replay_at = _aware(replay_at, "replay_at")
        if not (self._start <= replay_at < self._end):
            raise ValueError(
                f"REPLAY_AT {replay_at.isoformat()} is outside the fixture window "
                f"[{self._start.isoformat()}, {self._end.isoformat()})"
            )
        self._replay_at = replay_at
        self._wall = wall
        self._offset = wall() - replay_at
        self._obs = group_rows(rows)  # sorted by (ts, vehicle_id)
        self._ts = [o.ts for o in self._obs]
        self._by_train: dict[Train, list[TrainObservation]] = defaultdict(list)
        self._by_car: dict[str, list[tuple[datetime, Train]]] = defaultdict(list)
        for obs in self._obs:
            train = (obs.vehicle_id, obs.trip_id)
            self._by_train[train].append(obs)
            for car in obs.car_labels:
                self._by_car[car].append((obs.ts, train))
        self.snapshot = _ReplaySnapshot(self)

    @property
    def offset(self) -> timedelta:
        return self._offset

    @property
    def playable(self) -> timedelta:
        return self._end - self._replay_at

    def recorded_now(self) -> datetime:
        return self._wall() - self._offset

    def now(self) -> datetime:
        return self._wall()

    def snapshot_age_s(self) -> float:
        past_end = (self.recorded_now() - self._end).total_seconds()
        return max(0.0, past_end)

    def is_replay(self) -> bool:
        return True

    def trains_with_car(self, car_label: str, since: datetime) -> list[TrainObservation]:
        rec, lo = self.recorded_now(), since - self._offset
        trains = {train for ts, train in self._by_car.get(car_label, ()) if lo <= ts <= rec}
        return self._history(trains, lo, rec)

    def train_history(
        self, vehicle_id: str, trip_id: str | None, since: datetime
    ) -> list[TrainObservation]:
        return self._history({(vehicle_id, trip_id)}, since - self._offset, self.recorded_now())

    def _history(self, trains: set[Train], lo: datetime, rec: datetime) -> list[TrainObservation]:
        out = [
            dataclasses.replace(obs, ts=obs.ts + self._offset)
            for train in trains
            for obs in self._by_train.get(train, ())
            if lo <= obs.ts <= rec
        ]
        out.sort(key=lambda o: (o.ts, o.vehicle_id))
        return out


def _load_migrate():
    path = BACKEND.parent / "scripts" / "migrate.py"
    spec = importlib.util.spec_from_file_location("tdex_migrate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.migrate


def prepare_replay(conninfo: str, path: Path = DEFAULT_REPLAY_FIXTURE) -> dict:
    """Create/migrate a *_replay DB and load the fixture (unshifted), cars and tiers.

    Idempotent. Never touches catches, coin_ledger or users, so earlier demo catches stay.
    """
    from app.feed.backfill_cars import backfill
    from app.rarity.job import run_job

    name = _db_name(conninfo)
    if not name or not name.endswith(REPLAY_DB_SUFFIX):
        raise SystemExit(f"refusing to prepare database {name!r}: name must end in _replay")
    admin = make_conninfo(conninfo, dbname="postgres")
    with psycopg.connect(admin, autocommit=True) as c:
        if not c.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
            c.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
    _load_migrate()(conninfo)
    with psycopg.connect(conninfo, autocommit=True) as c:
        actual = c.execute("select current_database()").fetchone()[0]
        if actual != name:
            raise SystemExit(f"refusing to prepare: connected to {actual!r}, expected {name!r}")
        c.execute("truncate car_observations")
    header, _ = read_file(path)
    import_rows(path, conninfo)
    end = datetime.fromisoformat(header["end"]).astimezone(UTC)
    with psycopg.connect(conninfo) as c:
        backfill(c)
        run_job(c, end)  # every car tiered as of the end of the recording (D=1, provisional)
        stats = c.execute(
            "select (select count(*) from car_observations), (select count(*) from cars),"
            " (select count(*) from cars where tier is null), (select count(*) from stations)"
        ).fetchone()
    return dict(zip(("observations", "cars", "untiered", "stations"), stats, strict=True))


# --- CLI ---------------------------------------------------------------------------------


def summary_lines(rows: list[ObsRow]) -> list[str]:
    """route_id|distinct cars|rows, sorted by route (nulls last), like psql -At."""
    cars: dict[str | None, set[str]] = defaultdict(set)
    counts: Counter = Counter()
    for r in rows:
        cars[r.route_id].add(r.car_label)
        counts[r.route_id] += 1
    routes = sorted(counts, key=lambda k: (k is None, k or ""))
    return [f"{k or ''}|{len(cars[k])}|{counts[k]}" for k in routes]


def _iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return _aware(dt, value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.feed.fixture")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_exp = sub.add_parser("export")
    p_exp.add_argument("--start", required=True, type=_iso)
    p_exp.add_argument("--end", required=True, type=_iso)
    p_exp.add_argument("--out", required=True, type=Path)
    p_exp.add_argument("--database-url", default=None)
    p_imp = sub.add_parser("import")
    p_imp.add_argument("path", type=Path)
    p_imp.add_argument("--database-url", required=True)
    p_sum = sub.add_parser("summary")
    p_sum.add_argument("path", type=Path)
    p_rep = sub.add_parser("prepare-replay")
    p_rep.add_argument("--database-url", required=True)
    p_rep.add_argument("--fixture", type=Path, default=DEFAULT_REPLAY_FIXTURE)
    args = parser.parse_args(argv)

    if args.cmd == "prepare-replay":
        r = prepare_replay(args.database_url, args.fixture)
        print(
            f"database={_db_name(args.database_url)} observations={r['observations']} "
            f"cars={r['cars']} untiered={r['untiered']} stations={r['stations']}"
        )
        return 0

    if args.cmd == "export":
        conninfo = _conninfo(args.database_url)
        print(
            f"export: database {_db_name(conninfo)!r} [{args.start.isoformat()}, "
            f"{args.end.isoformat()})"
        )
        n = export(args.start, args.end, args.out, conninfo)
        size = args.out.stat().st_size
        print(f"rows={n} bytes={size} file={args.out.name}")
        if size > SIZE_WARN_BYTES:
            print(f"WARNING: {size} bytes is over 10 MB", file=sys.stderr)
        return 0
    if args.cmd == "import":
        print(f"import: database {_db_name(args.database_url)!r}")
        inserted = import_rows(args.path, args.database_url)  # guard runs first
        attempted = len(load_rows(args.path))
        print(f"rows attempted={attempted} inserted={inserted}")
        return 0
    header, rows = read_file(args.path)
    print(_dumps(header))
    for line in summary_lines(rows):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
