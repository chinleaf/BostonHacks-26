"""STUB (B1). B4 replaces this with the real catch endpoint."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import AwareDatetime, BaseModel, Field

from app.auth.deps import current_user
from app.auth.router import serve_example

router = APIRouter()


class CatchBody(BaseModel):
    car_label: str = Field(pattern=r"^[0-9]{1,4}$")
    lat: float
    lon: float
    accuracy_m: float = Field(gt=0)
    fix_ts: AwareDatetime
    idempotency_key: UUID
    is_simulated: bool = False


@router.post("/catch")
async def post_catch(body: CatchBody, user_id: int = Depends(current_user)) -> Response:
    return serve_example("catch_accepted.json")
