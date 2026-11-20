import hashlib
import json
from datetime import timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path
from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints,
    ValidationError, field_serializer, model_validator,
)
from sqlalchemy import text

from apps.api.auth import DB, Profile, denied, registered_roles

router = APIRouter(prefix="/api/v1", tags=["Program"])
Staff = Annotated[Profile, Depends(registered_roles("admin", "organizer"))]
Reader = Annotated[Profile, Depends(registered_roles("participant", "organizer", "admin"))]
RecordID = Annotated[int, Path(gt=0, lt=2**63)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250, pattern=r"^[^\x00]+$")]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000, pattern=r"^[^\x00]+$")]


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProgramFields(Fields):
    title: Name
    description: Description
    location: Name
    speaker: Name | None = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def chronological(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("End time must be later than start time")
        return self

    @field_serializer("starts_at", "ends_at", when_used="json")
    def moscow_time(self, value):
        return value.astimezone(timezone(timedelta(hours=3))).isoformat()


class ProgramPatch(Fields):
    title: Name | None = None
    description: Description | None = None
    location: Name | None = None
    speaker: Name | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None


class ProgramRecord(ProgramFields):
    title: str
    description: str
    location: str
    speaker: str | None
    id: int


class PointPatch(Fields):
    title: Name | None = None
    description: Description | None = None
    kind: Name | None = None


class PointFields(Fields):
    title: Name
    description: Description
    kind: Name
    program_item_id: Annotated[int, Field(strict=True, gt=0, lt=2**63)] | None = None
    reward: Annotated[int, Field(strict=True, gt=0, le=2**53-1)]


class PointRecord(Fields):
    title: str
    description: str
    kind: str
    program_item_id: int | None
    reward: int
    id: int


class ScheduleEntry(ProgramRecord):
    activities: list[PointRecord]


async def schedule(db):
    rows = (await db.execute(text("""
        SELECT p.*, COALESCE((
            SELECT jsonb_agg(to_jsonb(a) || jsonb_build_object('reward', trim_scale(a.reward)) ORDER BY a.id)
            FROM activities a WHERE a.program_item_id=p.id
        ), '[]'::jsonb) AS activities
        FROM program_items p ORDER BY p.starts_at,p.id
    """))).mappings()
    return [ScheduleEntry.model_validate(row) for row in rows]


@router.get("/program", response_model=list[ScheduleEntry])
async def program(reader: Reader, db: DB):
    return await schedule(db)


@router.get("/staff/program", response_model=list[ScheduleEntry])
async def staff_program(staff: Staff, db: DB):
    return await schedule(db)


@router.get("/staff/activities", response_model=list[PointRecord])
async def points(staff: Staff, db: DB):
    rows = (await db.execute(text("SELECT * FROM activities ORDER BY id"))).mappings()
    return [point_record(row) for row in rows]


def point_record(row):
    return PointRecord.model_validate({**row, "reward": int(row["reward"])})


async def save(db, actor, key, payload, *, is_point, record_id=None):
    table = "activities" if is_point else "program_items"
    action = ("activity" if is_point else "program_item") + ("_created" if record_id is None else "_updated")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise denied(422, "empty_change", "Укажите хотя бы одно поле.")
    fingerprint = json.dumps([record_id, payload.model_dump(mode="json", exclude_unset=True)], sort_keys=True)
    params = {"actor": actor.id, "action": action, "key": key,
              "digest": hashlib.sha256(fingerprint.encode()).digest()}
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:lock,0))"),
                     {"lock": json.dumps([actor.id, action, key])})
    cached = (await db.execute(text("""
        SELECT request_hash,result FROM idempotency_keys WHERE user_id=:actor AND action=:action AND key=:key
    """), params)).mappings().one_or_none()
    if cached:
        if cached["request_hash"] != params["digest"]:
            raise denied(409, "key_reused", "Ключ повтора уже использован для другого запроса.")
        return cached["result"]

    before = None
    if record_id is None:
        if is_point and payload.program_item_id is not None:
            exists = await db.scalar(text("SELECT id FROM program_items WHERE id=:id FOR KEY SHARE"),
                                     {"id": payload.program_item_id})
            if exists is None:
                raise denied(404, "program_not_found", "Запись программы не найдена.")
        values = payload.model_dump()
        columns = ", ".join(values)
        bindings = ", ".join(f":{k}" for k in values)
        statement = f"INSERT INTO {table} ({columns}) VALUES ({bindings}) RETURNING *"
    else:
        row = (await db.execute(text(f"SELECT * FROM {table} WHERE id=:id FOR UPDATE"),
                                {"id": record_id})).mappings().one_or_none()
        if row is None:
            raise denied(404, "record_not_found", "Запись не найдена.")
        before = point_record(row) if is_point else ProgramRecord.model_validate(row)
        try:
            type(before).model_validate({**before.model_dump(), **changes})
        except ValidationError:
            raise denied(422, "invalid_change", "Проверьте обязательные поля и границы времени.") from None
        assignments = ", ".join(f"{k}=:{k}" for k in changes)
        values = {**changes, "id": record_id}
        statement = f"UPDATE {table} SET {assignments} WHERE id=:id RETURNING *"
    row = (await db.execute(text(statement), values)).mappings().one()
    after = point_record(row) if is_point else ProgramRecord.model_validate(row)
    params.update(id=after.id, kind="activity" if is_point else "program_item",
                  old=before.model_dump_json() if before else None, result=after.model_dump_json())
    await db.execute(text("""
        INSERT INTO audit_log(actor_id,action,object_type,object_id,old_values,new_values)
        VALUES (:actor,:action,:kind,:id,CAST(:old AS jsonb),CAST(:result AS jsonb))
    """), params)
    await db.execute(text("""
        INSERT INTO idempotency_keys(user_id,action,key,request_hash,result)
        VALUES (:actor,:action,:key,:digest,CAST(:result AS jsonb))
    """), params)
    return after


@router.post("/staff/program", response_model=ProgramRecord, status_code=201)
async def create_entry(payload: ProgramFields, staff: Staff, key: Key, db: DB):
    return await save(db, staff, key, payload, is_point=False)


@router.patch("/staff/program/{record_id}", response_model=ProgramRecord)
async def change_entry(record_id: RecordID, payload: ProgramPatch, staff: Staff, key: Key, db: DB):
    return await save(db, staff, key, payload, is_point=False, record_id=record_id)


@router.post("/staff/activities", response_model=PointRecord, status_code=201)
async def create_point(payload: PointFields, staff: Staff, key: Key, db: DB):
    return await save(db, staff, key, payload, is_point=True)


@router.patch("/staff/activities/{record_id}", response_model=PointRecord)
async def change_point(record_id: RecordID, payload: PointPatch, staff: Staff, key: Key, db: DB):
    return await save(db, staff, key, payload, is_point=True, record_id=record_id)
