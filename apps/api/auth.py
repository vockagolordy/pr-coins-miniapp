import hashlib
import hmac
import os
import secrets
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_serializer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from apps.api.telegram_auth import telegram_user_id
from packages.db.ledger import record_user_action

router = APIRouter(prefix="/api/v1", tags=["Authentication"])
COOKIE = "prcoins_session"
LIFETIME = timedelta(hours=24)
FIELDS = "id, telegram_id, role, full_name, registered_at"


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    init_data: str = Field(alias="initData", min_length=1, max_length=16384)


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$"
        ),
    ]


class Profile(BaseModel):
    id: int
    telegram_id: int
    role: Literal["participant", "volunteer", "organizer", "admin"]
    full_name: str | None
    registered_at: datetime | None

    @field_serializer("registered_at")
    def moscow_time(self, value: datetime | None):
        return value.astimezone(timezone(timedelta(hours=3))).isoformat() if value else None


def denied(status, code, message):
    return HTTPException(status, {"code": code, "message": message})


def check_origin(request: Request) -> bool:
    url = urlsplit(os.getenv("MINI_APP_URL", ""))
    local = (
        os.getenv("APP_ENV") == "local-test"
        and url.scheme == "http"
        and url.hostname in {"localhost", "127.0.0.1", "::1"}
    )
    if not url.hostname or url.username or url.password or not (url.scheme == "https" or local):
        raise denied(503, "auth_unconfigured", "Вход пока не настроен.")
    if request.headers.get("origin") != f"{url.scheme}://{url.netloc}":
        raise denied(403, "invalid_origin", "Источник запроса не разрешён.")
    return not local


def csrf_token(token: str) -> str:
    return hmac.digest(token.encode(), b"prcoins-csrf-v1", hashlib.sha256).hex()


async def connection(request: Request):
    async with request.app.state.db.begin() as db:
        yield db


DB = Annotated[AsyncConnection, Depends(connection, scope="function")]


async def current_profile(request: Request, response: Response, db: DB) -> Profile:
    token = request.cookies.get(COOKIE, "")
    session_hash = hashlib.sha256(token.encode()).digest()
    row = (
        (
            await db.execute(
                text(f"""
        SELECT {FIELDS} FROM users JOIN sessions ON sessions.user_id=users.id
        WHERE token_hash=:hash AND expires_at > now() AND revoked_at IS NULL
    """),
                {"hash": session_hash},
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(401, "invalid_session", "Войдите через Telegram.")
    csrf = csrf_token(token)
    if request.method not in {"GET", "HEAD"}:
        check_origin(request)
        if not hmac.compare_digest(request.headers.get("X-CSRF-Token", "").encode(), csrf.encode()):
            raise denied(403, "invalid_csrf", "Не удалось подтвердить запрос.")
    response.headers["X-CSRF-Token"] = csrf
    response.headers["Cache-Control"] = "no-store"
    return Profile(**row)


Current = Annotated[Profile, Depends(current_profile)]


def registered_roles(*roles: str):
    def require(profile: Current):
        if profile.role not in roles:
            raise denied(403, "role_forbidden", "Для вашей роли действие недоступно.")
        if not profile.registered_at:
            raise denied(403, "registration_required", "Завершите регистрацию.")
        return profile

    return require


@router.post("/auth/telegram", response_model=Profile)
async def login(payload: Login, request: Request, response: Response, db: DB):
    secure = check_origin(request)
    secret = os.getenv("BOT_TOKEN")
    if not secret:
        raise denied(503, "auth_unconfigured", "Вход пока не настроен.")
    try:
        uid = telegram_user_id(payload.init_data, secret)
    except ValueError, RecursionError:
        raise denied(401, "invalid_init_data", "Данные Telegram недействительны.") from None
    created = await db.scalar(
        text("""
        INSERT INTO users (telegram_id, role) VALUES (:uid, 'participant')
        ON CONFLICT (telegram_id) DO NOTHING RETURNING id
    """),
        {"uid": uid},
    )
    if created is not None:
        await record_user_action(
            db, user_id=created, actor_id=None, action="role_assigned", reason="Default participant role"
        )
    profile = (
        (await db.execute(text(f"SELECT {FIELDS} FROM users WHERE telegram_id=:uid"), {"uid": uid}))
        .mappings()
        .one()
    )
    token = secrets.token_urlsafe(32)
    await db.execute(
        text("""
        INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (:hash, :uid, :expires)
    """),
        {
            "hash": hashlib.sha256(token.encode()).digest(),
            "uid": profile["id"],
            "expires": datetime.now(UTC) + LIFETIME,
        },
    )
    response.set_cookie(
        COOKIE,
        token,
        path="/api/v1",
        max_age=int(LIFETIME.total_seconds()),
        httponly=True,
        secure=secure,
        samesite="lax",
    )
    response.headers["X-CSRF-Token"] = csrf_token(token)
    response.headers["Cache-Control"] = "no-store"
    return profile


@router.get("/me")
async def me(profile: Current) -> Profile:
    return profile


@router.post("/me/registration", response_model=Profile)
async def register(payload: Registration, profile: Current, db: DB):
    params = {"uid": profile.id, "name": payload.full_name}
    row = (
        (
            await db.execute(
                text(f"""
        UPDATE users SET full_name=:name, registered_at=clock_timestamp()
        WHERE id=:uid AND registered_at IS NULL RETURNING {FIELDS}
    """),
                params,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is not None:
        await record_user_action(
            db, user_id=profile.id, actor_id=profile.id, action="registered", reason="Registration completed"
        )
        return row
    existing = (await db.execute(text(f"SELECT {FIELDS} FROM users WHERE id=:uid"), params)).mappings().one()
    if existing["full_name"] != payload.full_name:
        raise denied(409, "already_registered", "Регистрация уже завершена.")
    return existing


@router.post("/auth/logout")
async def logout(request: Request, response: Response, profile: Current, db: DB):
    token = request.cookies[COOKIE]
    await db.execute(
        text("UPDATE sessions SET revoked_at=now() WHERE token_hash=:hash"),
        {"hash": hashlib.sha256(token.encode()).digest()},
    )
    response.delete_cookie(
        COOKIE, path="/api/v1", secure=check_origin(request), httponly=True, samesite="lax"
    )
    return {"status": "logged_out"}


@router.get("/staff/participants/{user_id}", response_model=Profile)
async def participant(
    user_id: Annotated[int, Path(gt=0, lt=2**63)],
    staff: Annotated[Profile, Depends(registered_roles("admin", "organizer"))],
    db: DB,
):
    row = (
        (
            await db.execute(
                text(f"SELECT {FIELDS} FROM users WHERE id=:uid AND role='participant'"), {"uid": user_id}
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404, "participant_not_found", "Участник не найден.")
    return row
