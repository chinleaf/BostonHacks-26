"""LiveFeed: the real FeedReader (app.core.types). Live snapshot + car_observations history.

DB access is sync because the frozen protocol methods are sync. One lazily created
psycopg_pool.ConnectionPool, opened on the first history query, so importing or starting
the app never touches the DB.
"""

from __future__ import annotations

import math
import threading
from datetime import UTC, datetime

from psycopg_pool import ConnectionPool

from app.core.config import get_settings
from app.core.types import TrainObservation
from app.feed.snapshot import Clock, Snapshot


def utc_now() -> datetime:
    """The only wall-clock read for catch and read code (CLAUDE.md invariant 1)."""
    return datetime.now(UTC)


_TRAINS_FOR_CAR = """
select distinct vehicle_id, trip_id
from car_observations
where car_label = %s and ts >= %s
"""

_TRAIN_OBSERVATIONS = """
select o.ts, o.vehicle_id, o.trip_id, o.route_id, o.stop_id, o.current_status, o.lat, o.lon,
       array_agg(o.car_label order by o.car_label)
from car_observations o
join unnest(%s::text[], %s::text[]) as t(vehicle_id, trip_id)
  on o.vehicle_id = t.vehicle_id and o.trip_id is not distinct from t.trip_id
where o.ts >= %s
group by o.ts, o.vehicle_id, o.trip_id, o.route_id, o.stop_id, o.current_status, o.lat, o.lon
order by o.ts, o.vehicle_id
"""

Train = tuple[str, str | None]  # (vehicle_id, trip_id)


class LiveFeed:  # implements app.core.types.FeedReader
    def __init__(
        self, snapshot: Snapshot | None, conninfo: str | None, clock: Clock = utc_now
    ) -> None:
        self._snapshot = snapshot
        self._conninfo = conninfo
        self._clock = clock
        self._pool: ConnectionPool | None = None
        self._pool_lock = threading.Lock()

    @property
    def snapshot(self) -> Snapshot | None:
        return self._snapshot

    # --- FeedReader ---------------------------------------------------------------------

    def now(self) -> datetime:
        return self._clock()

    def snapshot_age_s(self) -> float:
        if self._snapshot is None:
            return math.inf  # not embedded: /catch answers FEED_STALE, deliberately
        return self._snapshot.age_s()

    def is_replay(self) -> bool:
        return False

    def trains_with_car(self, car_label: str, since: datetime) -> list[TrainObservation]:
        return self.trains_with_car_detailed(car_label, since)[0]

    def train_history(
        self, vehicle_id: str, trip_id: str | None, since: datetime
    ) -> list[TrainObservation]:
        return self._history([(vehicle_id, trip_id)], since)[0]

    def close(self) -> None:
        with self._pool_lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.close()

    # --- detail (used by inspect) -------------------------------------------------------

    def trains_with_car_detailed(
        self, car_label: str, since: datetime
    ) -> tuple[list[TrainObservation], set[tuple[str, datetime]]]:
        """Like trains_with_car, plus the (vehicle_id, ts) keys that came only from the
        snapshot (not yet in the DB)."""
        with self._conn() as conn:
            rows = conn.execute(_TRAINS_FOR_CAR, (car_label, since)).fetchall()
        trains: list[Train] = [(r[0], r[1]) for r in rows]
        if self._snapshot is not None:
            live = self._snapshot.vehicle_for_car(car_label)
            if live is not None and live.ts >= since:
                key = (live.vehicle_id, live.trip_id)
                if key not in trains:
                    trains.append(key)
        return self._history(trains, since)

    # --- internals ----------------------------------------------------------------------

    def _history(
        self, trains: list[Train], since: datetime
    ) -> tuple[list[TrainObservation], set[tuple[str, datetime]]]:
        if not trains:
            return [], set()
        with self._conn() as conn:
            rows = conn.execute(
                _TRAIN_OBSERVATIONS,
                ([t[0] for t in trains], [t[1] for t in trains], since),
            ).fetchall()
        out = [
            TrainObservation(
                ts=r[0].astimezone(UTC),
                vehicle_id=r[1],
                trip_id=r[2],
                route_id=r[3],
                stop_id=r[4],
                current_status=r[5],
                lat=r[6],
                lon=r[7],
                car_labels=tuple(r[8]),
            )
            for r in rows
        ]
        snapshot_only: set[tuple[str, datetime]] = set()
        if self._snapshot is not None:
            seen = {(o.vehicle_id, o.ts) for o in out}
            wanted = set(trains)
            for vid in {t[0] for t in trains}:
                live = self._snapshot.vehicle(vid)
                if live is None or live.ts < since:
                    continue
                if (live.vehicle_id, live.trip_id) not in wanted:
                    continue
                key = (live.vehicle_id, live.ts)
                if key in seen:
                    continue
                out.append(live)
                snapshot_only.add(key)
        out.sort(key=lambda o: (o.ts, o.vehicle_id))
        return out, snapshot_only

    def _conn(self):
        with self._pool_lock:
            if self._pool is None:
                conninfo = self._conninfo or get_settings().require("database_url")
                self._pool = ConnectionPool(
                    conninfo,
                    min_size=1,
                    max_size=4,
                    open=True,
                    kwargs={"autocommit": True},
                )
            pool = self._pool
        return pool.connection()
