"""Batch insert of ObsRows into car_observations, plus a cars row for each new label.

One transaction per event: the observations insert, then the cars insert. The connection is
passed in: this module never opens connections or reads env. New cars are born
common and provisional (A8) so tier is never null; the writer never UPDATEs cars, and the
rarity job (A5) owns every later change to tier, tier_provisional and tier_computed_at.
"""

from __future__ import annotations

import psycopg

from app.feed.stations import line_for_route
from app.feed.stream import ObsRow

_INSERT = """
insert into car_observations
  (ts, car_label, vehicle_id, trip_id, route_id, stop_id, current_status, lat, lon)
select * from unnest(
  %s::timestamptz[], %s::text[], %s::text[], %s::text[], %s::text[], %s::text[],
  %s::text[], %s::double precision[], %s::double precision[]
)
on conflict (car_label, ts) do nothing
"""

# do nothing, not update: the live stream only brings later timestamps for an existing car.
_INSERT_CARS = """
insert into cars (label, line, series, first_seen, tier, tier_provisional)
select u.*, 'common', true from unnest(%s::text[], %s::text[], %s::text[], %s::timestamptz[]) as u
on conflict (label) do nothing
"""


def car_rows(rows: list[ObsRow]) -> list[tuple[str, str, str, object]]:
    """(label, line, series, first_seen) per distinct label with a mapped route: the earliest
    row's ts and line."""
    first: dict[str, ObsRow] = {}
    for r in rows:
        if line_for_route(r.route_id) is None:
            continue
        cur = first.get(r.car_label)
        if cur is None or r.ts < cur.ts:
            first[r.car_label] = r
    return [
        (label, line_for_route(r.route_id).value, label[:2], r.ts)
        for label, r in sorted(first.items())
    ]


async def write_rows(conn: psycopg.AsyncConnection, rows: list[ObsRow]) -> int:
    """Insert rows; return how many were actually inserted (duplicates are dropped)."""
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
    cars = car_rows(rows)
    async with conn.transaction(), conn.cursor() as cur:
        await cur.execute(_INSERT, params)
        inserted = cur.rowcount
        if cars:
            await cur.execute(_INSERT_CARS, tuple(list(col) for col in zip(*cars, strict=True)))
    return inserted
