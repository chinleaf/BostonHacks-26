"""STUB (B1). A replaces this with the real /health."""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.auth.router import serve_example

router = APIRouter()


@router.get("/health")
async def health() -> Response:
    return serve_example("health.json")
