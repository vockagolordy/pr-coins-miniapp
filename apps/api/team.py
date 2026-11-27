from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import Field
from sqlalchemy import text

from apps.api.auth import DB, Current, Profile, Registration, denied, registered_roles, revoke_sessions
from apps.api.awards import Cancellation, PathID, Staff
from apps.api.idempotency import Key, begin_mutation
from apps.api.program import Fields
from packages.db.ledger import record_user_action

router = APIRouter(prefix="/api/v1", tags=["Team"])
TeamRole = Literal["volunteer", "organizer"]
TeamStaff = Annotated[Profile, Depends(registered_roles("admin", "organizer", "volunteer"))]
TEAM_ROLES = ("volunteer", "organizer")
Code = Annotated[str, Path(pattern="^[A-F0-9]{12}$")]
PUBLIC = "code,user_id,full_name,requested_role,status"


class Application(Registration):
    requested_role: TeamRole


class Decision(Fields):
    result: Literal["volunteer", "organizer", "reject"]


class AccessChange(Cancellation):
    disabled: Annotated[bool, Field(strict=True)]


class AccessResult(Fields):
    disabled: bool


def reviewable_roles(manager: Profile):
    return TEAM_ROLES if manager.role == "admin" else ("volunteer",)


async def latest(db, uid):
    return (
        (
            await db.execute(
                text(f"""
        SELECT {PUBLIC} FROM team_requests WHERE user_id=:uid ORDER BY created_at DESC,code DESC LIMIT 1
    """),
                {"uid": uid},
            )
        )
        .mappings()
        .one_or_none()
    )


@router.get("/me/team-request")
async def own_request(profile: Current, db: DB):
    return await latest(db, profile.id)


@router.post("/me/team-request")
async def apply(payload: Application, profile: Current, db: DB):
    if profile.role is not None:
        raise denied(409, "role_assigned", "Роль на мероприятии уже назначена. Обратитесь к администратору.")
    previous = await latest(db, profile.id)
    if previous and previous["status"] == "pending":
        if (
            previous["full_name"] == payload.full_name
            and previous["requested_role"] == payload.requested_role
        ):
            return previous
        raise denied(409, "pending", "Для изменения данных сначала отзовите заявку.")
    row = (
        (
            await db.execute(
                text(f"""
        INSERT INTO team_requests(user_id,full_name,requested_role) VALUES (:uid,:full_name,:requested_role)
        RETURNING {PUBLIC}
    """),
                dict(payload.model_dump(), uid=profile.id),
            )
        )
        .mappings()
        .one()
    )
    await record_user_action(
        db,
        user_id=profile.id,
        actor_id=profile.id,
        action="team_requested",
        reason="Заявка в команду",
        new_values={"code": row["code"], "role": payload.requested_role},
    )
    return row


@router.post("/me/team-request/{code}/withdraw")
async def withdraw(code: Code, profile: Current, db: DB):
    row = (
        (
            await db.execute(
                text(f"""
        UPDATE team_requests SET status='withdrawn' WHERE user_id=:uid AND code=:code AND status='pending'
        RETURNING {PUBLIC}
    """),
                {"uid": profile.id, "code": code},
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(409, "request_closed", "Эта заявка уже закрыта.")
    await record_user_action(
        db,
        user_id=profile.id,
        actor_id=profile.id,
        action="team_withdrawn",
        reason="Заявитель отозвал заявку",
        new_values={"code": code},
    )
    return row


@router.get("/staff/team")
async def directory(
    staff: TeamStaff,
    db: DB,
    view: Literal["pending", "members"],
    after_id: Annotated[int, Query(ge=0, lt=2**63)] = 0,
):
    if view == "pending":
        if staff.role == "volunteer":
            raise denied(403, "role_forbidden", "Для вашей роли действие недоступно.")
        roles = reviewable_roles(staff)
        query = """SELECT r.user_id AS id,r.full_name,r.requested_role AS role,r.code,false AS disabled,
                          u.telegram_username
                   FROM team_requests r JOIN users u ON u.id=r.user_id
                   WHERE r.status='pending' AND r.user_id>:after
                   AND r.requested_role=ANY(CAST(:roles AS text[])) ORDER BY r.user_id LIMIT 51"""
    else:
        roles = TEAM_ROLES
        query = """SELECT id,full_name,role,NULL::text AS code,access_disabled AS disabled
                   FROM users WHERE role=ANY(CAST(:roles AS text[])) AND id>:after ORDER BY id LIMIT 51"""
    rows = (await db.execute(text(query), {"roles": roles, "after": after_id})).mappings().all()
    return {"items": rows[:50], "next": rows[49]["id"] if len(rows) > 50 else None}


async def locked_application(db, code):
    # All transitions lock the applicant before locking the request (including withdrawal).
    uid = await db.scalar(text("SELECT user_id FROM team_requests WHERE code=:code"), {"code": code})
    if uid is None:
        raise denied(404, "unknown_request", "Заявка не найдена.")
    await db.execute(text("SELECT id FROM users WHERE id=:uid FOR UPDATE"), {"uid": uid})
    return (
        (
            await db.execute(
                text(f"SELECT {PUBLIC} FROM team_requests WHERE code=:code FOR UPDATE"), {"code": code}
            )
        )
        .mappings()
        .one()
    )


async def close_application(db, row, actor_id, role):
    if row["status"] != "pending":
        raise denied(409, "request_closed", "Эта заявка уже обработана.")
    params = {
        "uid": row["user_id"],
        "role": role,
        "name": row["full_name"],
        "code": row["code"],
        "status": "approved" if role else "rejected",
    }
    if role:
        uid = await db.scalar(
            text("""
            UPDATE users SET role=:role,full_name=:name,registered_at=clock_timestamp()
            WHERE id=:uid AND role IS NULL AND registered_at IS NULL AND NOT blocked RETURNING id
        """),
            params,
        )
        if uid is None:
            raise denied(409, "role_assigned", "Назначить роль этому профилю невозможно.")
        await revoke_sessions(db, uid)
    await db.execute(text("UPDATE team_requests SET status=:status WHERE code=:code"), params)
    await record_user_action(
        db,
        user_id=row["user_id"],
        actor_id=actor_id,
        action="role_assigned" if role else "team_rejected",
        reason="Решение по заявке в команду",
        new_values={"code": row["code"], "role": role, "status": params["status"]},
    )
    return {"status": params["status"]}


@router.post("/staff/team/requests/{code}/decision")
async def decide(code: Code, payload: Decision, staff: Staff, db: DB):
    row = await locked_application(db, code)
    roles = reviewable_roles(staff)
    if row["requested_role"] not in roles or (payload.result != "reject" and payload.result not in roles):
        raise denied(403, "role_forbidden", "Недостаточно прав для этой роли.")
    return await close_application(db, row, staff.id, None if payload.result == "reject" else payload.result)


async def set_access(db, uid, actor_id, disabled, reason):
    await db.execute(
        text("UPDATE users SET access_disabled=:disabled WHERE id=:uid"), {"uid": uid, "disabled": disabled}
    )
    await revoke_sessions(db, uid)
    await record_user_action(
        db,
        user_id=uid,
        actor_id=actor_id,
        action="access_disabled" if disabled else "access_restored",
        reason=reason,
        old_values={"disabled": not disabled},
        new_values={"disabled": disabled},
    )


@router.post("/staff/team/members/{user_id}/access")
async def access(user_id: PathID, payload: AccessChange, staff: Staff, key: Key, db: DB):
    if staff.role != "admin":
        raise denied(403, "role_forbidden", "Изменить доступ сотрудника может только администратор.")
    member = (
        (
            await db.execute(
                text(
                    "SELECT access_disabled FROM users WHERE id=:uid AND role=ANY(CAST(:roles AS text[])) FOR UPDATE"
                ),
                {"uid": user_id, "roles": TEAM_ROLES},
            )
        )
        .mappings()
        .one_or_none()
    )
    if not member:
        raise denied(403, "role_forbidden", "Недостаточно прав для этой роли.")
    change = await begin_mutation(db, staff.id, "staff_access", key, user_id, payload)
    if change.cached is not None:
        return change.cached
    if member["access_disabled"] != payload.disabled:
        await set_access(db, user_id, staff.id, payload.disabled, payload.reason)
    result = AccessResult(disabled=payload.disabled)
    await change.remember(result)
    return result
