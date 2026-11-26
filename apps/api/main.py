import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, timezone
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from apps.api.auth import router as auth_router
from apps.api.awards import router as awards_router
from apps.api.finals import router as finals_router
from apps.api.local_sessions import router
from apps.api.posts import router as posts_router
from apps.api.program import router as program_router
from apps.api.qr import router as qr_router
from apps.api.ranking import router as ranking_router
from apps.api.request_limits import RequestLimits
from apps.api.support import router as support_router
from apps.api.team import router as team_router
from packages.db.connection import create_engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_engine()
    app.state.db = engine
    app.state.local_key = secrets.token_bytes(32)
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="Пиар-коины", lifespan=lifespan)
app.add_middleware(RequestLimits)
app.include_router(auth_router)
app.include_router(awards_router)
app.include_router(program_router)
app.include_router(qr_router)
app.include_router(posts_router)
app.include_router(ranking_router)
app.include_router(finals_router)
app.include_router(team_router)
app.include_router(support_router)
if os.getenv("ENABLE_LOCAL_SESSIONS", "0") == "1":
    if os.getenv("APP_ENV") != "local-test":
        raise RuntimeError("Local sessions require APP_ENV=local-test")
    app.include_router(router)

logger = logging.getLogger("prcoins.requests")
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False


@app.middleware("http")
async def log_request(request: Request, call_next):
    request.state.received_at = datetime.now(UTC)
    request_id = uuid4().hex
    started = monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        logger.info(
            json.dumps(
                {
                    "time": datetime.now(timezone(timedelta(hours=3))).isoformat(),
                    "request_id": request_id,
                    "method": request.method,
                    "route": getattr(request.scope.get("route"), "path", None),
                    "status": status,
                    "duration_ms": round((monotonic() - started) * 1000),
                }
            )
        )


@app.get("/health/live")
async def live():
    return {"status": "live"}


@app.get("/health/ready")
async def ready(request: Request):
    try:
        async with request.app.state.db.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except SQLAlchemyError, OSError:
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready"}
