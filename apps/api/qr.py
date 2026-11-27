import io
import math
import os
import secrets
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import segno
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, Field, field_serializer, model_validator
from sqlalchemy import text

from apps.api.auth import DB, Profile, denied, registered_roles
from apps.api.awards import (
    HistoryEntry,
    Participant,
    Staff,
    StaffEntry,
    finish,
    participant_row,
    require_unblocked,
    total,
)
from apps.api.idempotency import Key, begin_mutation
from apps.api.program import Fields, PointFields

router = APIRouter(prefix="/api/v1", tags=["QR"])
Display = Annotated[Profile, Depends(registered_roles("admin", "organizer", "volunteer"))]
MSK = timezone(timedelta(hours=3))


class Assignment(Fields):
    activity_id: Annotated[int, Field(strict=True, gt=0, lt=2**63)] | None = None
    new_activity: PointFields | None = None

    @model_validator(mode="after")
    def one_target(self):
        if (self.activity_id is None) == (self.new_activity is None):
            raise ValueError("Specify one assignment target")
        return self


class Schedule(Fields):
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def chronological(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("End must follow start")
        return self


class Duration(Fields):
    seconds: Annotated[int, Field(strict=True, gt=0, le=2147483647)]


class Code(BaseModel):
    code: str
    activity_id: int | None
    title: str | None
    reward: int | None
    status: str
    starts_at: datetime | None
    ends_at: datetime | None
    url: str

    @field_serializer("starts_at", "ends_at", when_used="json")
    def moscow_time(self, value):
        return value.astimezone(MSK).isoformat() if value else None


class StaffCode(Code):
    program_title: str | None = None


class Claim(BaseModel):
    outcome: Literal["awarded", "already_awarded", "cancelled"]
    transaction: HistoryEntry
    balance: int


def state(row, moment):
    if row["status"] in ("free", "closed"):
        return row["status"]
    if moment < row["starts_at"]:
        return "scheduled"
    if moment >= row["ends_at"]:
        return "expired"
    return "open"


def view(row, moment):
    base = urlsplit(os.environ.get("MINI_APP_URL", ""))
    if not base.hostname or base.scheme not in ("http", "https"):
        raise denied(503, "qr_url_unconfigured", "Адрес Mini App не настроен.")
    params = [(k, v) for k, v in parse_qsl(base.query, keep_blank_values=True) if k != "qr"]
    params.append(("qr", row["code"]))
    url = urlunsplit((base.scheme, base.netloc, base.path, urlencode(params), ""))
    return StaffCode.model_validate({**row, "status": state(row, moment), "url": url})


SELECT_CODE = """
    SELECT q.*, a.title, a.reward, p.title AS program_title FROM qr_codes q
    LEFT JOIN activities a ON a.id=q.activity_id
    LEFT JOIN program_items p ON p.id=a.program_item_id
"""


async def lookup(db, code, lock=""):
    row = (
        (await db.execute(text(SELECT_CODE + " WHERE q.code=:code " + lock), {"code": code}))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404, "unknown_qr", "Неизвестный QR-код.")
    return row


async def audit(db, actor, row_id, action, old, new):
    await db.execute(
        text("""
        INSERT INTO audit_log(actor_id,action,object_type,object_id,old_values,new_values)
        VALUES (:actor,:action,'qr',:id,CAST(:old AS jsonb),CAST(:new AS jsonb))
    """),
        {
            "actor": actor,
            "action": action,
            "id": row_id,
            "old": old.model_dump_json() if old else None,
            "new": new.model_dump_json(),
        },
    )


@router.get("/staff/qr", response_model=list[StaffCode])
async def codes(staff: Display, db: DB):
    condition = " WHERE q.activity_id IS NOT NULL" if staff.role == "volunteer" else ""
    rows = (await db.execute(text(SELECT_CODE + condition + " ORDER BY q.id"))).mappings()
    now = datetime.now(UTC)
    return [view(row, now) for row in rows]


@router.get("/staff/qr/{code}/image")
async def image(code: str, staff: Display, db: DB):
    row = await lookup(db, code)
    if staff.role == "volunteer" and row["activity_id"] is None:
        raise denied(404, "unknown_qr", "Неизвестный QR-код.")
    output = io.BytesIO()
    segno.make_qr(view(row, datetime.now(UTC)).url).save(output, kind="png", scale=8)
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/staff/qr", response_model=StaffCode, status_code=201)
async def generate(staff: Staff, key: Key, db: DB):
    mutation = await begin_mutation(db, staff.id, "qr_created", key, None, Fields())
    if mutation.cached is not None:
        return mutation.cached
    code = secrets.token_urlsafe(24)
    await db.execute(text("INSERT INTO qr_codes(code) VALUES (:code)"), {"code": code})
    row = await lookup(db, code)
    result = view(row, datetime.now(UTC))
    await audit(db, staff.id, row["id"], "qr_created", None, result)
    await mutation.remember(result)
    return result


@router.post("/staff/qr/{code}/assign", response_model=StaffCode)
async def assign(code: str, payload: Assignment, staff: Staff, key: Key, db: DB):
    mutation = await begin_mutation(db, staff.id, "qr_assigned", key, code, payload)
    if mutation.cached is not None:
        return mutation.cached
    row = await lookup(db, code, "FOR UPDATE OF q")
    if row["activity_id"] is not None:
        raise denied(409, "already_assigned", "Этот код уже назначен.")
    aid = payload.activity_id
    if payload.new_activity is not None:
        point = payload.new_activity
        if point.program_item_id is not None and not await db.scalar(
            text("SELECT id FROM program_items WHERE id=:id FOR KEY SHARE"), {"id": point.program_item_id}
        ):
            raise denied(404, "program_not_found", "Запись программы не найдена.")
        aid = await db.scalar(
            text("""
            INSERT INTO activities(program_item_id,title,description,kind,reward)
            VALUES (:program_item_id,:title,:description,:kind,:reward) RETURNING id
        """),
            point.model_dump(),
        )
        await db.execute(
            text("""
            INSERT INTO audit_log(actor_id,action,object_type,object_id,new_values)
            SELECT :actor,'activity_created','activity',id,to_jsonb(a) FROM activities a WHERE id=:id
        """),
            {"actor": staff.id, "id": aid},
        )
    elif not await db.scalar(text("SELECT id FROM activities WHERE id=:id FOR UPDATE"), {"id": aid}):
        raise denied(404, "activity_not_found", "Пункт не найден.")
    if await db.scalar(text("SELECT id FROM qr_codes WHERE activity_id=:id"), {"id": aid}):
        raise denied(409, "activity_has_qr", "Пункту уже назначен код.")
    await db.execute(
        text("""
        UPDATE qr_codes SET activity_id=:aid, assigned_at=clock_timestamp(), assigned_by=:actor, status='closed'
        WHERE id=:id
    """),
        {"id": row["id"], "actor": staff.id, "aid": aid},
    )
    now = datetime.now(UTC)
    result = view(await lookup(db, code), now)
    await audit(db, staff.id, row["id"], "qr_assigned", view(row, now), result)
    await mutation.remember(result)
    return result


async def window(db, staff, key, code, action, payload):
    mutation = await begin_mutation(db, staff.id, action, key, code, payload)
    if mutation.cached is not None:
        return mutation.cached
    row = await lookup(db, code, "FOR UPDATE OF q")
    now = datetime.now(UTC)
    before = view(row, now)
    if before.status == "free":
        raise denied(409, "free_qr", "Сначала назначьте код пункту.")
    start, end = before.starts_at, before.ends_at
    if action in ("qr_scheduled", "qr_rescheduled"):
        valid = (
            before.status == "scheduled"
            if action == "qr_rescheduled"
            else before.status in ("closed", "expired")
        )
        if not valid or payload.starts_at <= now:
            raise denied(409, "schedule_conflict", "Проверьте состояние окна и время начала.")
        status, start, end = "scheduled", payload.starts_at, payload.ends_at
    elif action == "qr_started":
        if before.status == "open":
            raise denied(409, "window_active", "Окно уже открыто.")
        status, start, end = "open", now, now + timedelta(seconds=payload.seconds)
    else:
        expected = "scheduled" if action == "qr_schedule_cancelled" else "open"
        if before.status != expected:
            raise denied(409, "window_conflict", "Состояние окна изменилось.")
        status, start, end = "closed", None, None
    await db.execute(
        text("""
        UPDATE qr_codes SET status=:status, starts_at=:start, ends_at=:end WHERE id=:id
    """),
        {"status": status, "start": start, "end": end, "id": row["id"]},
    )
    result = view(await lookup(db, code), now)
    if action == "qr_started" and before.status == "scheduled":
        closed = before.model_copy(update={"status": "closed", "starts_at": None, "ends_at": None})
        await audit(db, staff.id, row["id"], "qr_schedule_cancelled", before, closed)
        before = closed
    await audit(db, staff.id, row["id"], action, before, result)
    await mutation.remember(result)
    return result


@router.post("/staff/qr/{code}/schedule", response_model=StaffCode)
async def schedule(code: str, payload: Schedule, staff: Staff, key: Key, db: DB):
    return await window(db, staff, key, code, "qr_scheduled", payload)


@router.patch("/staff/qr/{code}/schedule", response_model=StaffCode)
async def reschedule(code: str, payload: Schedule, staff: Staff, key: Key, db: DB):
    return await window(db, staff, key, code, "qr_rescheduled", payload)


@router.post("/staff/qr/{code}/schedule/cancel", response_model=StaffCode)
async def unschedule(code: str, staff: Staff, key: Key, db: DB):
    return await window(db, staff, key, code, "qr_schedule_cancelled", Fields())


@router.post("/staff/qr/{code}/start", response_model=StaffCode)
async def start(code: str, payload: Duration, staff: Staff, key: Key, db: DB):
    return await window(db, staff, key, code, "qr_started", payload)


@router.post("/staff/qr/{code}/stop", response_model=StaffCode)
async def stop(code: str, staff: Staff, key: Key, db: DB):
    return await window(db, staff, key, code, "qr_stopped", Fields())


@router.get("/qr/{code}", response_model=Code)
async def preview(code: str, request: Request, participant: Participant, db: DB):
    return view(await lookup(db, code), request.state.received_at)


@router.post("/qr/{code}/claim", response_model=Claim)
async def claim(code: str, request: Request, participant: Participant, key: Key, db: DB):
    uid = participant.id
    mutation = await begin_mutation(db, uid, "qr_award", key, code, Fields())
    recipient = await participant_row(db, uid, lock=True)
    row = await lookup(db, code, "FOR SHARE OF q")
    received = request.state.received_at
    status = state(row, received)
    if status == "free":
        raise denied(409, "free_qr", "Код ещё не назначен.")
    params = {"uid": uid, "aid": row["activity_id"]}
    query = "SELECT * FROM point_transactions WHERE user_id=:uid AND activity_id=:aid"
    if mutation.cached is not None:
        params["previous_id"] = mutation.cached["transaction"]["id"]
        query += " AND id=:previous_id"
    previous = (
        (await db.execute(text(query + " ORDER BY (status='completed') DESC, id DESC LIMIT 1"), params))
        .mappings()
        .one_or_none()
    )
    if previous:
        result = Claim(
            outcome="already_awarded" if previous["status"] == "completed" else "cancelled",
            transaction=HistoryEntry.model_validate(previous),
            balance=await total(db, uid),
        )
        if mutation.cached is None:
            await mutation.remember(result)
        return result
    require_unblocked(recipient)
    if status != "open":
        raise denied(
            409,
            "window_" + status,
            {
                "scheduled": "Окно ещё не открыто.",
                "expired": "Время выдачи истекло.",
                "closed": "Выдача остановлена.",
            }[status],
        )
    point = (
        (
            await db.execute(
                text("""
        SELECT title,reward,kind,program_item_id FROM activities WHERE id=:aid FOR SHARE
    """),
                params,
            )
        )
        .mappings()
        .one()
    )
    if point["kind"] == "npk" and point["program_item_id"] is not None:
        same_section = await db.scalar(
            text("""
            SELECT EXISTS (SELECT 1 FROM point_transactions t JOIN activities a ON a.id=t.activity_id
            WHERE t.user_id=:uid AND a.kind='npk' AND a.program_item_id=:section)
        """),
            {"uid": uid, "section": point["program_item_id"]},
        )
        if same_section:
            raise denied(409, "section_credited", "За участие в этой секции НПК уже начислялись баллы.")
    last = await db.scalar(
        text("""
        SELECT max(created_at) FROM point_transactions WHERE user_id=:uid AND source='qr'
    """),
        params,
    )
    if last and received < last + timedelta(seconds=60):
        seconds = math.ceil((last + timedelta(seconds=60) - received).total_seconds())
        raise HTTPException(
            429,
            {"code": "qr_cooldown", "message": "Подождите перед следующим QR.", "retry_after": seconds},
            headers={"Retry-After": str(seconds)},
        )
    params.update(
        qr=row["id"],
        title=point["title"],
        amount=point["reward"],
        starts=row["starts_at"],
        ends=row["ends_at"],
    )
    awarded = (
        (
            await db.execute(
                text("""
        INSERT INTO point_transactions(user_id, activity_id, source, amount, activity_name_snapshot,
                                       qr_id, qr_starts_at, qr_ends_at, created_at)
        VALUES (:uid,:aid,'qr',:amount,:title,:qr,:starts,:ends,clock_timestamp()) RETURNING *
    """),
                params,
            )
        )
        .mappings()
        .one()
    )
    entry = StaffEntry.model_validate(awarded)
    result = await finish(mutation, entry, uid, "qr_award", "QR claim", None)
    return Claim(outcome="awarded", transaction=HistoryEntry.model_validate(awarded), balance=result.balance)
