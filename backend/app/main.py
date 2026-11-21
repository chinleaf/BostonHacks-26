"""The T-Dex API app. Frozen at M0: nobody edits this after B1."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import feed
from app.auth import router as auth_router
from app.catch import router as catch_router
from app.core import db
from app.core.types import ApiError
from app.feed import router as feed_router
from app.read import router as read_router


def error_response(status: int, code: str, message: str) -> Response:
    """The single error shape, serialized exactly like contract/examples/*.json."""
    body = json.dumps({"error": {"code": code, "message": message}}, indent=2) + "\n"
    return Response(content=body, status_code=status, media_type="application/json")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await feed.start(app)
    try:
        yield
    finally:
        await feed.stop(app)
        await db.close()


app = FastAPI(title="T-Dex", lifespan=lifespan)

app.include_router(feed_router.router)
app.include_router(auth_router.router)
app.include_router(catch_router.router)
app.include_router(read_router.router)


@app.exception_handler(ApiError)
async def _api_error(request: Request, exc: ApiError) -> Response:
    return error_response(exc.status, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError) -> Response:
    message = "Invalid request"
    errors = exc.errors()
    if errors:
        first = errors[0]
        loc = ".".join(str(part) for part in first.get("loc", ()))
        message = f"Invalid request: {loc}: {first.get('msg', 'invalid')}"
    return error_response(422, "VALIDATION_ERROR", message)


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException) -> Response:
    if exc.status_code == 404:
        return error_response(404, "NOT_FOUND", "Not found")
    if exc.status_code == 405:
        return error_response(405, "METHOD_NOT_ALLOWED", "Method not allowed")
    return error_response(exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))
