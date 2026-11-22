"""Read endpoints. Wiring only: all SQL lives in queries.py and leaderboard.py."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.auth.deps import current_user
from app.core.db import get_conn
from app.core.types import ApiError, Line
from app.feed import get_feed
from app.read import leaderboard as lb
from app.read import queries
from app.read.stations import router as stations_router

router = APIRouter()
router.include_router(stations_router)

UNAUTHORIZED = ("UNAUTHORIZED", "Missing or invalid token")

UserId = Annotated[int, Depends(current_user)]

# Opened inside each handler rather than via Depends(get_conn): FastAPI runs dependencies
# before it validates query params, so a bad ?line= would otherwise touch the DB first.
connection = asynccontextmanager(get_conn)


@router.get("/me")
async def me(user_id: UserId) -> dict:
    now = get_feed().now()
    async with connection() as conn:
        body = await queries.fetch_me(conn, user_id)
        if body is None:  # a valid token for a user that no longer exists
            raise ApiError(401, *UNAUTHORIZED)
        body.update(await lb.coin_ranks(conn, user_id, now))
    return body


@router.get("/dex")
async def dex(line: Annotated[Line, Query()], user_id: UserId) -> dict:
    async with connection() as conn:
        return await queries.fetch_dex(conn, user_id, line)


@router.get("/cars/{label}")
async def car(label: str, user_id: UserId) -> dict:
    async with connection() as conn:
        body = await queries.fetch_car(conn, user_id, label)
    if body is None:
        raise ApiError(404, "NOT_FOUND", "Not found")
    return body


@router.get("/leaderboard")
async def leaderboard(
    window: Annotated[Literal["day", "week", "all"], Query()],
    metric: Annotated[Literal["coins", "cars"], Query()],
    user_id: UserId,
) -> dict:
    now = get_feed().now()
    async with connection() as conn:
        body = await lb.leaderboard(conn, user_id, window, metric, now)
    if body is None:
        raise ApiError(401, *UNAUTHORIZED)
    return body
