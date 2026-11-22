"""STUB (E0). C8 replaces this with the real GET /me/stations. Owned by C (E0 carve-out)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.auth.deps import current_user
from app.auth.router import serve_example

router = APIRouter()


@router.get("/me/stations")
async def me_stations(user_id: Annotated[int, Depends(current_user)]) -> Response:
    return serve_example("me_stations.json")
