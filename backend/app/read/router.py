"""STUB (B1). D2 and D3 replace this with the real read endpoints."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from app.auth.deps import current_user
from app.auth.router import serve_example
from app.core.types import Line

router = APIRouter()

UserId = Annotated[int, Depends(current_user)]


@router.get("/me")
async def me(user_id: UserId) -> Response:
    return serve_example("me.json")


@router.get("/dex")
async def dex(line: Annotated[Line, Query()], user_id: UserId) -> Response:
    return serve_example("dex_red.json")


@router.get("/cars/{label}")
async def car(label: str, user_id: UserId) -> Response:
    return serve_example("car_detail.json")


@router.get("/leaderboard")
async def leaderboard(
    window: Annotated[Literal["day", "week", "all"], Query()],
    metric: Annotated[Literal["coins", "cars"], Query()],
    user_id: UserId,
) -> Response:
    return serve_example("leaderboard_day_coins.json")
