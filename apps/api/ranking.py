from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, StrictBool
from sqlalchemy import text

from apps.api.auth import DB, denied, revoke_sessions
from apps.api.awards import (
    Cancellation,
    Cursor,
    Limit,
    Participant,
    PathID,
    Staff,
    StaffEntry,
    participant_row,
)
from apps.api.idempotency import Key, begin_mutation
from packages.db.ledger import record_user_action

router = APIRouter(prefix="/api/v1", tags=["Contest"])
Offset = Annotated[int, Query(ge=0, lt=2**63)]

RANKING = """
    WITH balances AS (
        SELECT u.id,u.full_name,u.registered_at,coalesce(sum(t.amount),0) AS balance
        FROM contest_participants u LEFT JOIN point_transactions t
          ON t.user_id=u.id AND t.status='completed'
        GROUP BY u.id,u.full_name,u.registered_at
    ), ranked AS (
        SELECT *,rank() OVER (ORDER BY balance DESC) AS place FROM balances
    )
"""


class Place(BaseModel):
    place: int
    balance: int


class PublicPlace(Place):
    name: str


class Leaderboard(BaseModel):
    top: list[PublicPlace]
    own: Place | None


class StaffPlace(Place):
    id: int
    full_name: str


class SearchEntry(BaseModel):
    id: int
    full_name: str | None
    telegram_id: int
    telegram_username: str | None
    balance: int
    blocked: bool
    registered: bool


class ActivityCount(BaseModel):
    id: int
    title: str
    participants: int


class Operation(StaffEntry):
    full_name: str
    author_name: str | None
    qr_id: int | None
    publication_url: str | None


class BlockChange(Cancellation):
    blocked: StrictBool


class BlockStatus(BaseModel):
    user_id: int
    blocked: bool


class RoleReset(BaseModel):
    user_id: int


def public_name(full_name):
    parts = full_name.split()
    return f"{parts[1]} {parts[0][0]}." if len(parts) >= 2 else full_name.strip()


@router.get("/me/ranking", response_model=Leaderboard)
async def leaderboard(profile: Participant, db: DB):
    rows = (
        await db.execute(
            text(
                RANKING
                + """
        SELECT * FROM ranked WHERE place<=10 OR id=:uid ORDER BY place,registered_at,id
    """
            ),
            {"uid": profile.id},
        )
    ).mappings()
    top = []
    own = None
    for row in rows:
        if row["id"] == profile.id:
            own = Place.model_validate(row)
        if row["place"] <= 10:
            name = public_name(row["full_name"])
            top.append(PublicPlace(name=name, **row))
    return Leaderboard(top=top, own=own)


@router.get("/staff/ranking", response_model=list[StaffPlace])
async def ranking(staff: Staff, db: DB, offset: Offset = 0, limit: Limit = 50):
    return (
        (
            await db.execute(
                text(
                    RANKING
                    + """
        SELECT * FROM ranked ORDER BY place,registered_at,id LIMIT :limit OFFSET :offset
    """
                ),
                {"limit": limit, "offset": offset},
            )
        )
        .mappings()
        .all()
    )


@router.get("/staff/participants", response_model=list[SearchEntry])
async def search(
    staff: Staff,
    db: DB,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    after_id: Cursor = None,
    limit: Limit = 50,
    include_unregistered: bool = False,
):
    query = q.strip()
    if not query or "\x00" in query:
        raise denied(422, "invalid_search", "Введите ФИО, ID или @ник в Telegram.")
    return (
        (
            await db.execute(
                text("""
        SELECT u.id,u.full_name,u.telegram_id,u.telegram_username,u.blocked,u.registered_at IS NOT NULL AS registered,
               coalesce(sum(t.amount),0) AS balance
        FROM users u LEFT JOIN point_transactions t ON t.user_id=u.id AND t.status='completed'
        WHERE u.role='participant' AND u.id>:after
          AND (
            (u.registered_at IS NOT NULL AND
             strpos(lower(u.full_name COLLATE "pg_c_utf8"),lower(CAST(:q AS text) COLLATE "pg_c_utf8"))>0)
            OR ((u.registered_at IS NOT NULL OR :include_unregistered) AND
                (u.id::text=:q OR u.telegram_id::text=:q OR lower(u.telegram_username COLLATE "C")=:username))
          )
        GROUP BY u.id ORDER BY u.id LIMIT :limit
    """),
                {
                    "q": None if query.startswith("@") else query,
                    "username": query.removeprefix("@").lower(),
                    "after": after_id or 0,
                    "limit": limit,
                    "include_unregistered": include_unregistered and staff.role == "admin",
                },
            )
        )
        .mappings()
        .all()
    )


@router.get("/staff/statistics/activities", response_model=list[ActivityCount])
async def statistics(staff: Staff, db: DB, after_id: Cursor = None, limit: Limit = 50):
    return (
        (
            await db.execute(
                text("""
        SELECT a.id,a.title,count(DISTINCT t.user_id) AS participants
        FROM activities a LEFT JOIN point_transactions t ON t.activity_id=a.id AND t.status='completed'
        WHERE a.id>:after GROUP BY a.id ORDER BY a.id LIMIT :limit
    """),
                {"after": after_id or 0, "limit": limit},
            )
        )
        .mappings()
        .all()
    )


@router.get("/staff/transactions", response_model=list[Operation])
async def operations(staff: Staff, db: DB, before_id: Cursor = None, limit: Limit = 50):
    cursor = (
        ""
        if before_id is None
        else """
        WHERE (t.created_at,t.id)<(SELECT created_at,id FROM point_transactions WHERE id=:cursor)
    """
    )
    return (
        (
            await db.execute(
                text(
                    """
        SELECT t.*,u.full_name,a.full_name AS author_name,p.url AS publication_url
        FROM point_transactions t JOIN users u ON u.id=t.user_id
        LEFT JOIN users a ON a.id=t.author_id LEFT JOIN post_requests p ON p.id=t.post_request_id
    """
                    + cursor
                    + " ORDER BY t.created_at DESC,t.id DESC LIMIT :limit"
                ),
                {"cursor": before_id, "limit": limit},
            )
        )
        .mappings()
        .all()
    )


@router.post("/staff/participants/{user_id}/block", response_model=BlockStatus)
async def set_block(user_id: PathID, payload: BlockChange, staff: Staff, key: Key, db: DB):
    if staff.role != "admin":
        raise denied(403, "role_forbidden", "Изменить блокировку участника может только администратор.")
    mutation = await begin_mutation(db, staff.id, "set_block", key, user_id, payload)
    if mutation.cached is not None:
        return mutation.cached
    row = await participant_row(db, user_id, lock=True)
    if row["blocked"] == payload.blocked:
        raise denied(409, "block_unchanged", "Этот статус блокировки уже установлен.")
    await db.execute(
        text("UPDATE users SET blocked=:blocked WHERE id=:id"), {"id": user_id, "blocked": payload.blocked}
    )
    await record_user_action(
        db,
        user_id=user_id,
        actor_id=staff.id,
        action="participant_blocked" if payload.blocked else "participant_unblocked",
        reason=payload.reason,
        old_values={"blocked": row["blocked"]},
        new_values={"blocked": payload.blocked},
    )
    result = BlockStatus(user_id=user_id, blocked=payload.blocked)
    await mutation.remember(result)
    return result


@router.post("/staff/participants/{user_id}/reset-role", response_model=RoleReset)
async def reset_role(user_id: PathID, payload: Cancellation, staff: Staff, key: Key, db: DB):
    if staff.role != "admin":
        raise denied(403, "role_forbidden", "Сбросить роль может только администратор.")
    mutation = await begin_mutation(db, staff.id, "participant_role_reset", key, user_id, payload)
    if mutation.cached is not None:
        return mutation.cached
    status = await db.scalar(
        text("SELECT public.reset_participant_role(:admin_id,:user_id)"),
        {"admin_id": staff.id, "user_id": user_id},
    )
    if status == "forbidden":
        raise denied(403, "role_forbidden", "Сбросить роль может только администратор.")
    if status == "not_found":
        raise denied(404, "participant_not_found", "Участник не найден.")
    if status == "blocked":
        raise denied(409, "participant_blocked", "Сначала снимите блокировку участника.")
    if status == "has_history":
        raise denied(
            409,
            "participant_has_history",
            "Сброс недоступен, если у профиля есть начисления, заявки за публикации, "
            "вопросы или действующая заявка в команду.",
        )
    if status != "reset":
        raise RuntimeError("Unexpected participant role reset result")
    await revoke_sessions(db, user_id)
    await record_user_action(
        db,
        user_id=user_id,
        actor_id=staff.id,
        action="participant_role_reset",
        reason=payload.reason,
        old_values={"role": "participant"},
        new_values={"role": None, "registered": False},
    )
    result = RoleReset(user_id=user_id)
    await mutation.remember(result)
    return result
