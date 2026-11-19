from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from packages.db.connection import create_engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_engine()
    app.state.db = engine
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="Пиар-коины", lifespan=lifespan)


@app.get("/health/live")
async def live():
    return {"status": "live"}


@app.get("/health/ready")
async def ready(request: Request):
    try:
        async with request.app.state.db.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready"}
