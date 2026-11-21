"""Batch insert of car_observations rows. One statement per event.

The connection is passed in: this module never opens connections or reads env, so A2 reuses it.
"""

from __future__ import annotations

import psycopg

from app.feed.stream import ObsRow

INSERT_SQL = """
insert into car_observations
  (ts, car_label, vehicle_id, trip_id, route_id, stop_id, current_status, lat, lon)
select * from unnest(
  %s::timestamptz[], %s::text[], %s::text[], %s::text[], %s::text[],
  %s::text[], %s::text[], %s::double precision[], %s::double precision[]
)
on conflict (car_label, ts) do nothing
"""


async def write_rows(conn: psycopg.AsyncConnection, rows: list[ObsRow]) -> int:
    """Insert rows; returns the number actually inserted (duplicates are skipped)."""
    if not rows:
        return 0
    params = (
        [r.ts for r in rows],
        [r.car_label for r in rows],
        [r.vehicle_id for r in rows],
        [r.trip_id for r in rows],
        [r.route_id for r in rows],
        [r.stop_id for r in rows],
        [r.current_status for r in rows],
        [r.lat for r in rows],
        [r.lon for r in rows],
    )
    async with conn.cursor() as cur:
        await cur.execute(INSERT_SQL, params)
        return max(cur.rowcount, 0)
