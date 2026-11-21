"""Read endpoints. Wiring only: all SQL lives in queries.py and leaderboard.py."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from app.auth.deps import current_user
from app.auth.router import serve_example
from app.core.db import get_conn
from app.core.types import ApiError, Line
from app.read import queries

router = APIRouter()

UserId = Annotated[int, Depends(current_user)]

# Opened inside each handler rather than via Depends(get_conn): FastAPI runs dependencies
# before it validates query params, so a bad ?line= would otherwise touch the DB first.
connection = asynccontextmanager(get_conn)


@router.get("/me")
async def me(user_id: UserId) -> dict:
    async with connection() as conn:
        body = await queries.fetch_me(conn, user_id)
    if body is None:  # a valid token for a user that no longer exists
        raise ApiError(401, "UNAUTHORIZED", "Missing or invalid token")
    body.update(rank_day=None, rank_week=None, rank_all=None)  # D3 fills these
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
) -> Response:
    return serve_example("leaderboard_day_coins.json")  # D3 replaces this stub
