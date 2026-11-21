import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import text

from apps.api.auth import DB, denied
from apps.api.awards import Participant, Staff
from apps.api.final_export import export_workbook
from apps.api.idempotency import Key, begin_mutation
from apps.api.program import Fields
from apps.api.ranking import public_name
from packages.db.contest import snapshot
from packages.db.ledger import record_user_action

router = APIRouter(prefix="/api/v1", tags=["Contest results"])
Prize = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$"),
]
MSK = timezone(timedelta(hours=3))


class Draw(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prizes: tuple[Prize, Prize, Prize]


class Candidate(BaseModel):
    id: int
    full_name: str
    balance: int


class Award(BaseModel):
    place: int
    prize: str
    winner: Candidate | None


class Final(BaseModel):
    id: int
    recorded_at: datetime
    published_at: datetime | None = None
    recorded_by: int
    candidates: list[Candidate]
    winners: list[Award]


def allocate(candidates, prizes):
    remaining = list(candidates)
    winners = []
    for place, prize in enumerate(prizes, 1):
        winner = None
        if remaining:
            highest = max(c.balance for c in remaining)
            winner = secrets.choice([c for c in remaining if c.balance == highest])
            remaining.remove(winner)
        winners.append(Award(place=place, prize=prize, winner=winner))
    return winners


@router.post("/staff/finals", response_model=Final, status_code=201)
async def draw(payload: Draw, staff: Staff, key: Key, db: DB):
    mutation = await begin_mutation(db, staff.id, "finalize_contest", key, None, payload)
    if mutation.cached is not None:
        return mutation.cached
    await db.execute(text("SELECT id FROM event_settings WHERE id=1 FOR UPDATE"))
    if await db.scalar(text("SELECT EXISTS(SELECT FROM contest_results WHERE export_snapshot IS NOT NULL)")):
        raise denied(409, "contest_finalized", "Итоги уже зафиксированы.")
    instant, data = await snapshot(db)
    candidates = [Candidate.model_validate(p) for p in data["participants"] if not p["blocked"]]
    winners = allocate(candidates, payload.prizes)
    values = {
        "candidates": [c.model_dump() for c in candidates],
        "winners": [w.model_dump() for w in winners],
    }
    params = {
        "actor": staff.id,
        "instant": instant,
        "summary": json.dumps(values),
        "snapshot": json.dumps(data),
    }
    record_id = await db.scalar(
        text("""
        WITH event AS (
            INSERT INTO audit_log(actor_id,action,object_type,object_id,created_at,new_values)
            VALUES (:actor,'finalize_contest','contest',1,:instant,CAST(:summary AS jsonb)) RETURNING id,new_values
        )
        INSERT INTO contest_results(recorded_at,recorded_by,nomination,candidates,winners,audit_id,export_snapshot)
        SELECT :instant,:actor,'main_prizes',new_values->'candidates',new_values->'winners',id,CAST(:snapshot AS jsonb)
        FROM event RETURNING id
    """),
        params,
    )
    for award in winners:
        if award.winner:
            await record_user_action(
                db,
                user_id=award.winner.id,
                actor_id=staff.id,
                action="prize_awarded",
                reason=award.prize,
                new_values={"result_id": record_id, "place": award.place, "balance": award.winner.balance},
            )
    result = Final(
        id=record_id,
        recorded_at=instant.astimezone(MSK),
        recorded_by=staff.id,
        candidates=candidates,
        winners=winners,
    )
    await mutation.remember(result)
    return result


@router.get("/staff/finals", response_model=Final)
async def read_final(staff: Staff, db: DB):
    row = (
        (
            await db.execute(
                text("""
        SELECT r.id,r.recorded_at,r.recorded_by,r.candidates,r.winners,a.created_at AS published_at FROM contest_results r
        LEFT JOIN audit_log a ON a.action='publish_finals' AND a.object_type='contest_result' AND a.object_id=r.id
        WHERE export_snapshot IS NOT NULL
    """)
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404, "finals_unavailable", "Итоги пока недоступны.")
    return Final.model_validate(
        dict(
            row,
            recorded_at=row["recorded_at"].astimezone(MSK),
            published_at=row["published_at"].astimezone(MSK) if row["published_at"] else None,
        )
    )


class Publication(BaseModel):
    published_at: datetime


@router.post("/staff/finals/publish", response_model=Publication)
async def publish(staff: Staff, key: Key, db: DB):
    mutation = await begin_mutation(db, staff.id, "publish_finals", key, None, Fields())
    if mutation.cached is not None:
        return mutation.cached
    await db.execute(text("SELECT id FROM event_settings WHERE id=1 FOR UPDATE"))
    final = await read_final(staff, db)
    instant = final.published_at
    if instant is None:
        instant = await db.scalar(
            text("""
            INSERT INTO audit_log(actor_id,action,object_type,object_id,created_at)
            VALUES (:actor,'publish_finals','contest_result',:id,statement_timestamp()) RETURNING created_at
        """),
            {"actor": staff.id, "id": final.id},
        )
    result = Publication(published_at=instant.astimezone(MSK))
    await mutation.remember(result)
    return result


@router.get("/me/finals")
async def public_results(profile: Participant, db: DB):
    row = (
        (
            await db.execute(
                text("""
        SELECT r.winners,a.created_at FROM contest_results r JOIN audit_log a ON a.object_id=r.id
        WHERE r.export_snapshot IS NOT NULL AND a.action='publish_finals' AND a.object_type='contest_result'
    """)
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404, "finals_unavailable", "Итоги пока недоступны.")
    awards = []
    for award in row["winners"]:
        winner = award["winner"]
        name = None
        if winner:
            name = public_name(winner["full_name"])
        awards.append(
            {
                "place": award["place"],
                "prize": award["prize"],
                "name": name,
                "own": bool(winner and winner["id"] == profile.id),
            }
        )
    return {"published_at": row["created_at"].astimezone(MSK), "winners": awards}


@router.get("/staff/finals/export.xlsx", response_class=Response)
async def export(staff: Staff, db: DB):
    row = (
        (
            await db.execute(
                text("""
        SELECT recorded_at,export_snapshot,winners FROM contest_results WHERE export_snapshot IS NOT NULL
    """)
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404, "finals_unavailable", "Итоги пока недоступны.")
    data = export_workbook(row["export_snapshot"], row["winners"], row["recorded_at"].astimezone(MSK))
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="pr-coins-finals.xlsx"',
            "Cache-Control": "no-store",
        },
    )
