"""STUB (B1). B2 replaces this with real sign-in.

serve_example lives here until B2 rewrites this file; other stub routers import it.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

CONTRACT_DIR = Path(
    os.environ.get("CONTRACT_DIR") or Path(__file__).resolve().parents[3] / "contract"
)


def serve_example(name: str, status: int = 200) -> Response:
    """Serve a contract example file from disk, byte for byte."""
    return Response(
        content=(CONTRACT_DIR / "examples" / name).read_bytes(),
        status_code=status,
        media_type="application/json",
    )


router = APIRouter()


class AppleSignIn(BaseModel):
    identity_token: str


class DevSignIn(BaseModel):
    handle: str = Field(pattern=r"^[a-z0-9_]{3,20}$")


@router.post("/auth/apple")
async def auth_apple(body: AppleSignIn) -> Response:
    return serve_example("auth_token.json")


@router.post("/auth/dev")
async def auth_dev(body: DevSignIn) -> Response:
    return serve_example("auth_token.json")
