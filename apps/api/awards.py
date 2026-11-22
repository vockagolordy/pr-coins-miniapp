from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_serializer
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from apps.api.auth import DB, Profile, denied, registered_roles
from apps.api.idempotency import Key, begin_mutation
from packages.db.ledger import queue_post_notice, record_user_action

router = APIRouter(prefix="/api/v1", tags=["Awards"])
Staff = Annotated[Profile, Depends(registered_roles("organizer", "admin"))]
Participant = Annotated[Profile, Depends(registered_roles("participant"))]
ID = Annotated[int, Field(strict=True, gt=0, lt=2**63)]
PathID = Annotated[int, Path(gt=0, lt=2**63)]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[int | None, Query(gt=0, lt=2**63)]
Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000, pattern=r"^[^\x00]+$")
]


class Cancellation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Reason


class ManualAward(Cancellation):
    user_id: ID
    amount: Annotated[int, Field(strict=True, gt=0, le=2**53 - 1)]
    activity_id: ID | None = None


class HistoryEntry(BaseModel):
    id: int
    source: Literal["manual", "qr", "post", "attendance"]
    status: Literal["completed", "cancelled"]
    amount: int
    activity_id: int | None
    activity_name_snapshot: str | None
    post_request_id: int | None
    reason: str | None
    created_at: datetime
    cancelled_at: datetime | None
    cancel_reason: str | None

    @field_serializer("created_at", "cancelled_at", when_used="json")
    def moscow_time(self, value):
        return value.astimezone(timezone(timedelta(hours=3))).isoformat() if value else None


class StaffEntry(HistoryEntry):
    user_id: int
    author_id: int | None
    cancelled_by: int | None


class PersonalHistoryRow(HistoryEntry):
    status: Literal["completed", "cancelled", "pending", "rejected", "duplicate"]
    kind: Literal["clip", "story"] | None
    url: str | None
    previous_id: int | None


class StaffHistoryRow(PersonalHistoryRow):
    user_id: int
    author_id: int | None
    cancelled_by: int | None


class AwardResult(BaseModel):
    transaction: StaffEntry
    balance: int


async def participant_row(db, user_id, *, lock=False):
    statement = "SELECT role, registered_at, blocked FROM users WHERE id=:uid"
    if lock:
        statement += " FOR UPDATE"
    row = (await db.execute(text(statement), {"uid": user_id})).mappings().one_or_none()
    if not row or row["role"] != "participant":
        raise denied(404, "participant_not_found", "Участник не найден.")
    if not row["registered_at"]:
        raise denied(409, "registration_required", "Участник ещё не завершил регистрацию.")

    return row


def require_unblocked(row):
    if row["blocked"]:
        raise denied(
            409, "participant_blocked", "Участник заблокирован. Новые заявки и начисления недоступны."
        )


async def total(db, user_id):
    return int(
        await db.scalar(
            text("""
        SELECT coalesce(sum(amount),0) FROM point_transactions WHERE user_id=:uid AND status='completed'
    """),
            {"uid": user_id},
        )
    )


async def history(db, user_id, before_id, limit):
    query = """
        SELECT * FROM (
            SELECT id,source,status,amount,activity_id,activity_name_snapshot,post_request_id,reason,
                   created_at,cancelled_at,cancel_reason,user_id,author_id,cancelled_by,
                   NULL::text AS kind,NULL::text AS url,NULL::bigint AS previous_id
            FROM point_transactions WHERE user_id=:uid AND source <> 'post'
            UNION ALL
            SELECT history_id,'post',CASE status WHEN 'approved' THEN 'completed' ELSE status END,
                   reward,NULL,NULL,id,reason,submitted_at,cancelled_at,cancel_reason,user_id,
                   reviewed_by,cancelled_by,kind,url,previous_id
            FROM post_requests WHERE user_id=:uid
        ) entries WHERE true
    """
    if before_id is not None:
        query += " AND id < :cursor"
    rows = await db.execute(
        text(query + " ORDER BY id DESC LIMIT :limit"), {"uid": user_id, "cursor": before_id, "limit": limit}
    )
    return rows.mappings().all()


async def credit_attendance(db, question, actor):
    visits = (
        (
            await db.execute(
                text("""
        SELECT v.id,v.title,v.reward FROM activities q JOIN activities v
          ON v.program_item_id=q.program_item_id AND v.kind='visit'
        WHERE q.id=:aid AND q.kind='question' ORDER BY v.id FOR SHARE OF q,v
    """),
                {"aid": question.activity_id},
            )
        )
        .mappings()
        .all()
    )
    if not visits:
        return
    if len(visits) > 1:
        raise denied(409, "ambiguous_visit", "Для этого выступления указано несколько пунктов посещения.")
    visit = visits[0]
    reason = f"За вопрос на выступлении (операция №{question.id})"
    row = (
        (
            await db.execute(
                text("""
        INSERT INTO point_transactions(user_id,activity_id,activity_name_snapshot,source,amount,reason,created_at)
        SELECT :uid,:aid,:title,'attendance',:amount,:reason,clock_timestamp()
        WHERE NOT EXISTS (SELECT FROM point_transactions WHERE user_id=:uid AND activity_id=:aid)
        RETURNING *
    """),
                {
                    "uid": question.user_id,
                    "aid": visit["id"],
                    "title": visit["title"],
                    "amount": visit["reward"],
                    "reason": reason,
                },
            )
        )
        .mappings()
        .one_or_none()
    )
    if row:
        await record_user_action(
            db,
            user_id=question.user_id,
            actor_id=actor,
            action="attendance_award",
            reason=reason,
            transaction_id=row["id"],
            new_values=StaffEntry.model_validate(row).model_dump(mode="json"),
        )


async def finish(mutation, entry, actor, action, reason, before=None):
    try:
        await record_user_action(
            mutation.db,
            user_id=entry.user_id,
            actor_id=actor,
            action=action,
            reason=reason,
            transaction_id=entry.id,
            post_request_id=entry.post_request_id,
            old_values=before.model_dump(mode="json") if before else None,
            new_values=entry.model_dump(mode="json"),
        )
    except SQLAlchemyError:
        raise denied(503, "journal_unavailable", "Не удалось сохранить журнал операции.") from None
    if action in ("manual_award", "qr_award") and entry.activity_id is not None:
        await credit_attendance(mutation.db, entry, actor)
    result = AwardResult(transaction=entry, balance=await total(mutation.db, entry.user_id))
    await mutation.remember(result)
    return result


@router.get("/me/balance")
async def balance(profile: Participant, db: DB):
    return {"balance": await total(db, profile.id)}


@router.get("/me/history", response_model=list[PersonalHistoryRow])
async def personal_history(profile: Participant, db: DB, before_id: Cursor = None, limit: Limit = 50):
    return await history(db, profile.id, before_id, limit)


@router.get("/staff/participants/{user_id}/history", response_model=list[StaffHistoryRow])
async def participant_history(
    user_id: PathID, staff: Staff, db: DB, before_id: Cursor = None, limit: Limit = 50
):
    await participant_row(db, user_id)
    return await history(db, user_id, before_id, limit)


@router.post("/staff/transactions", response_model=AwardResult, status_code=201)
async def issue(payload: ManualAward, staff: Staff, key: Key, db: DB):
    mutation = await begin_mutation(db, staff.id, "manual_award", key, None, payload)
    if mutation.cached is not None:
        return mutation.cached
    require_unblocked(await participant_row(db, payload.user_id, lock=True))
    params = dict(payload.model_dump(), actor=staff.id, snapshot=None)
    if payload.activity_id is not None:
        params["snapshot"] = await db.scalar(
            text("SELECT title FROM activities WHERE id=:activity_id FOR SHARE"), params
        )
        if params["snapshot"] is None:
            raise denied(404, "activity_not_found", "Пункт выдачи не найден.")
        existing = await db.scalar(
            text("""
            SELECT id FROM point_transactions
            WHERE user_id=:user_id AND activity_id=:activity_id AND status='completed'
        """),
            params,
        )
        if existing is not None:
            raise denied(409, "activity_credited", "За этот пункт уже есть действующее начисление.")
    row = (
        (
            await db.execute(
                text("""
        INSERT INTO point_transactions(user_id,amount,source,activity_id,activity_name_snapshot,author_id,reason)
        VALUES (:user_id,:amount,'manual',:activity_id,:snapshot,:actor,:reason) RETURNING *
    """),
                params,
            )
        )
        .mappings()
        .one()
    )
    entry = StaffEntry.model_validate(row)
    return await finish(mutation, entry, staff.id, "manual_award", payload.reason)


@router.post("/staff/transactions/{transaction_id}/cancel", response_model=AwardResult)
async def cancel(transaction_id: PathID, payload: Cancellation, staff: Staff, key: Key, db: DB):
    mutation = await begin_mutation(db, staff.id, "cancel_award", key, transaction_id, payload)
    if mutation.cached is not None:
        return mutation.cached
    params = {"id": transaction_id, "actor": staff.id, "reason": payload.reason}
    uid = await db.scalar(text("SELECT user_id FROM point_transactions WHERE id=:id"), params)
    if uid is None:
        raise denied(404, "transaction_not_found", "Начисление не найдено.")
    await db.execute(text("SELECT id FROM users WHERE id=:uid FOR UPDATE"), {"uid": uid})
    row = (
        (await db.execute(text("SELECT * FROM point_transactions WHERE id=:id FOR UPDATE"), params))
        .mappings()
        .one()
    )
    before = StaffEntry.model_validate(row)
    if before.status != "completed":
        raise denied(409, "already_cancelled", "Начисление уже аннулировано.")
    if before.post_request_id is not None:
        updated = await db.scalar(
            text("""
            UPDATE post_requests SET status='cancelled', cancelled_at=now(), cancelled_by=:actor, cancel_reason=:reason
            WHERE id=:post_id AND status='approved' RETURNING id
        """),
            dict(params, post_id=before.post_request_id),
        )
        if updated is None:
            raise denied(409, "post_state_conflict", "Проверьте состояние связанной заявки.")
        await queue_post_notice(db, updated, uid, "cancelled", f"Начисление аннулировано. {payload.reason}")
    row = (
        (
            await db.execute(
                text("""
        UPDATE point_transactions SET status='cancelled', cancelled_at=now(), cancelled_by=:actor, cancel_reason=:reason
        WHERE id=:id RETURNING *
    """),
                params,
            )
        )
        .mappings()
        .one()
    )
    entry = StaffEntry.model_validate(row)
    return await finish(mutation, entry, staff.id, "cancel_award", payload.reason, before)
