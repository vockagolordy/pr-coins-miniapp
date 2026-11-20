import hashlib
import hmac
import secrets
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

Role = Literal["participant", "volunteer", "organizer", "admin"]
COOKIE = "prcoins_local_session"
TTL = 3600
router = APIRouter(prefix="/api/v1/local", tags=["Local testing"])


class Profile(BaseModel):
    role: Role


def require_loopback(request: Request):
    hosts = {"localhost", "127.0.0.1", "::1"}
    if not request.client or request.client.host not in hosts or request.url.hostname not in hosts:
        raise HTTPException(403, "Loopback required")
    origin = request.headers.get("origin")
    if origin and origin not in {
        f"http://{h}:{p}" for h in ("localhost", "127.0.0.1", "[::1]") for p in (5173, 8000)
    }:
        raise HTTPException(403, "Invalid origin")


@router.post("/session", response_model=Profile)
async def start(profile: Profile, request: Request, response: Response):
    require_loopback(request)
    if request.headers.get("x-local-demo") != "1":
        raise HTTPException(403, "Local demo header required")
    payload = f"{profile.role}.{int(time.time()) + TTL}.{secrets.token_hex(16)}"
    signature = hmac.new(request.app.state.local_key, payload.encode(), hashlib.sha256).hexdigest()
    response.set_cookie(
        COOKIE, f"{payload}.{signature}", max_age=TTL, httponly=True, samesite="strict", path="/api/v1/local"
    )
    response.headers["Cache-Control"] = "no-store"
    return profile


@router.get("/me", response_model=Profile)
async def me(request: Request, response: Response):
    require_loopback(request)
    token = request.cookies.get(COOKIE, "")
    payload, _, signature = token.rpartition(".")
    expected = hmac.new(request.app.state.local_key, payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(401, "Invalid local session")
    role, expiry, _ = payload.split(".")
    if int(expiry) <= time.time():
        raise HTTPException(401, "Expired local session")
    response.headers["Cache-Control"] = "no-store"
    return Profile(role=role)
