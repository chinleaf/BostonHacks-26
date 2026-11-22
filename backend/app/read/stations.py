"""GET /me/stations (C8, E0 carve-out owned by C). Contract: api.md, me_stations.json.

One row per parent station (catches.station_id) where the caller has at least one accepted
catch. Rejected catches and catches with no station never count. Plain SQL, no ORM.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from psycopg.rows import dict_row

from app.auth.deps import current_user
from app.core.db import get_conn

router = APIRouter()

# Opened inside the handler, as D's read routes do.
connection = asynccontextmanager(get_conn)

ME_STATIONS_SQL = """
select c.station_id,
       count(*)::int                    as catches,
       count(distinct c.car_label)::int as cars_discovered,
       max(c.server_ts)                 as last_catch_at
  from catches c
 where c.user_id = %(user_id)s
   and c.verdict = 'accepted'
   and c.station_id is not null
 group by c.station_id
 order by last_catch_at desc, c.station_id
"""


def _iso_z(ts: datetime) -> str:
    return ts.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


@router.get("/me/stations")
async def me_stations(user_id: Annotated[int, Depends(current_user)]) -> dict:
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(ME_STATIONS_SQL, {"user_id": user_id})
        rows = await cur.fetchall()
    return {
        "stations": [
            {
                "station_id": r["station_id"],
                "catches": r["catches"],
                "cars_discovered": r["cars_discovered"],
                "last_catch_at": _iso_z(r["last_catch_at"]),
            }
            for r in rows
        ]
    }
