"""POST /catch: verify, store and pay, in one transaction.

Accepted and rejected catches are both stored; only accepted ones get ledger rows.
FEED_STALE is our fault, not the player's: it returns 503 and stores nothing. A repeated
idempotency key returns the stored result and writes nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field

from app.auth.deps import current_user
from app.catch import store
from app.catch import thresholds as T
from app.catch.verify import (
    CONTEXT_REASONS,
    StationContext,
    fix_is_valid,
    player_station,
    station_context,
    verify,
)
from app.core.db import get_conn
from app.core.types import ApiError, CatchRequest, FeedReader, ReasonCode, StationIndex
from app.feed import get_feed, get_stations

router = APIRouter()


def feed_dep() -> FeedReader:
    return get_feed()


def stations_dep() -> StationIndex:
    return get_stations()


class CatchBody(BaseModel):
    car_label: str = Field(pattern=r"^[0-9]{1,4}$")
    lat: float
    lon: float
    accuracy_m: float = Field(gt=0)
    fix_ts: AwareDatetime
    idempotency_key: UUID
    is_simulated: bool = False

    def to_request(self) -> CatchRequest:
        return CatchRequest(
            car_label=self.car_label,
            lat=self.lat,
            lon=self.lon,
            accuracy_m=self.accuracy_m,
            fix_ts=self.fix_ts.astimezone(UTC),
            idempotency_key=self.idempotency_key,
            is_simulated=self.is_simulated,
        )


UserId = Annotated[int, Depends(current_user)]
Conn = Annotated[psycopg.AsyncConnection, Depends(get_conn)]
Feed = Annotated[FeedReader, Depends(feed_dep)]
Stations = Annotated[StationIndex, Depends(stations_dep)]


async def _stored(conn, row, user_id: int, feed: FeedReader) -> JSONResponse:
    if row["user_id"] != user_id:
        raise ApiError(422, "VALIDATION_ERROR", "idempotency_key already used")
    return JSONResponse(await store.build_response(conn, row, feed.is_replay()))


async def _station_context(
    conn, req: CatchRequest, stations: StationIndex, now: datetime
) -> StationContext | None:
    """B8: nearest station and train_here, read from car_observations only when useful."""
    if not fix_is_valid(req, now):
        return None
    nearby = []
    p = stations.nearest(req.lat, req.lon)
    if p is not None:
        nearby = await store.fetch_nearby_observations(
            conn, stations.neighbors(p.stop_id, T.STATION_HOPS),
            req.fix_ts - T.WINDOW_BEFORE_FIX, now,
        )
    return station_context(req, stations, nearby, now)


@router.post("/catch")
async def post_catch(
    body: CatchBody, user_id: UserId, conn: Conn, feed: Feed, stations: Stations
) -> JSONResponse:
    now = feed.now()  # the only "now" in this request
    req = body.to_request()
    async with conn.transaction():  # any raise below rolls everything back
        await store.lock_user(conn, user_id)

        existing = await store.find_by_key(conn, req.idempotency_key)
        if existing is not None:
            return await _stored(conn, existing, user_id, feed)

        known_car = await store.car_exists(conn, req.car_label)
        prior = await store.accepted_priors(conn, user_id, now - 2 * T.RIDE_WINDOW)
        verdict = verify(req, feed, stations, prior, known_car, now)

        if verdict.reason is ReasonCode.FEED_STALE:
            raise ApiError(503, "FEED_STALE", store.FEED_STALE_MESSAGE)

        is_discovery = verdict.accepted and not await store.has_accepted(
            conn, user_id, req.car_label
        )
        context = None
        if verdict.reason in CONTEXT_REASONS:  # even UNKNOWN_CAR: "No T nearby" wins
            context = await _station_context(conn, req, stations, now)
        player_station_id = None
        if verdict.accepted:  # B9: label the catch with the player's station when possible
            line = await store.car_line(conn, req.car_label)
            player_station_id = player_station(req, stations, line)
        catch_id = await store.insert_catch(
            conn, user_id, req, verdict, now, is_discovery, context, player_station_id
        )
        if catch_id is None:  # lost a race on the key despite the lock: return the winner
            return await _stored(conn, await store.find_by_key(conn, req.idempotency_key),
                                 user_id, feed)
        if verdict.accepted:
            await store.insert_ledger(conn, user_id, catch_id, is_discovery, now)
        row = await store.get_catch(conn, catch_id)
        return JSONResponse(await store.build_response(conn, row, feed.is_replay()))
