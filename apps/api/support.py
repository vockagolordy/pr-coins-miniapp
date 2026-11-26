from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, StringConstraints, field_serializer
from sqlalchemy import text

from apps.api.auth import DB, denied
from apps.api.awards import Cursor, Limit, Participant, PathID, Staff
from apps.api.idempotency import Key, begin_mutation

router = APIRouter(prefix="/api/v1", tags=["Support"])
MSK = timezone(timedelta(hours=3))


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]+$")
    ]


class Receipt(BaseModel):
    id: int


class Question(Receipt):
    question: str
    created_at: datetime
    answer: str | None
    answered_at: datetime | None

    @field_serializer("created_at", "answered_at", when_used="json")
    def moscow_time(self, value: datetime | None):
        return value.astimezone(MSK).isoformat() if value else None


class StaffQuestion(Question):
    participant_name: str
    responder_name: str | None


async def log_question(db, actor: int, question_id: int, action: str):
    await db.execute(
        text("""
        INSERT INTO audit_log(actor_id,action,object_type,object_id)
        VALUES (:actor,:action,'support_question',:question_id)
        """),
        {"actor": actor, "action": action, "question_id": question_id},
    )


@router.get("/me/questions", response_model=list[Question])
async def own_questions(
    participant: Participant, db: DB, before_id: Cursor = None, limit: Limit = 25, unread: bool = False
):
    rows = await db.execute(
        text("""
        SELECT id, question, created_at, answer, answered_at FROM support_questions
        WHERE user_id=:user_id AND (CAST(:before AS bigint) IS NULL OR id<:before)
            AND (NOT :unread OR (answered_at IS NOT NULL AND read_at IS NULL))
        ORDER BY id DESC LIMIT :limit
        """),
        {"user_id": participant.id, "before": before_id, "limit": limit, "unread": unread},
    )
    return rows.mappings().all()


@router.post("/me/questions", response_model=Receipt, status_code=201)
async def ask(payload: Message, participant: Participant, key: Key, db: DB):
    mutation = await begin_mutation(db, participant.id, "support_question_asked", key, None, payload)
    if mutation.cached is not None:
        return mutation.cached
    question_id = await db.scalar(
        text("INSERT INTO support_questions(user_id,question) VALUES (:user_id,:question) RETURNING id"),
        {"user_id": participant.id, "question": payload.text},
    )
    result = Receipt(id=question_id)
    await log_question(db, participant.id, question_id, "support_question_asked")
    await mutation.remember(result)
    return result


@router.post("/me/questions/{question_id}/read", status_code=204)
async def read_answer(question_id: PathID, participant: Participant, db: DB):
    result = await db.scalar(
        text("""
        UPDATE support_questions SET read_at=COALESCE(read_at,clock_timestamp())
        WHERE id=:id AND user_id=:user_id AND answered_at IS NOT NULL RETURNING id
        """),
        {"id": question_id, "user_id": participant.id},
    )
    if result is None:
        raise denied(404, "answer_not_found", "Ответ не найден.")


@router.get("/staff/questions", response_model=list[StaffQuestion])
async def staff_questions(
    staff: Staff, db: DB, before_id: Cursor = None, limit: Limit = 25, answered: bool | None = None
):
    rows = await db.execute(
        text("""
        SELECT q.id, q.question, q.created_at, q.answer, q.answered_at,
               participant.full_name AS participant_name, responder.full_name AS responder_name
        FROM support_questions q
        JOIN users participant ON participant.id=q.user_id
        LEFT JOIN users responder ON responder.id=q.answered_by
        WHERE (CAST(:before AS bigint) IS NULL OR q.id<:before)
            AND (CAST(:answered AS boolean) IS NULL OR (q.answered_at IS NOT NULL)=:answered)
        ORDER BY q.id DESC LIMIT :limit
        """),
        {"before": before_id, "limit": limit, "answered": answered},
    )
    return rows.mappings().all()


@router.post("/staff/questions/{question_id}/answer", response_model=Receipt)
async def answer(question_id: PathID, payload: Message, staff: Staff, key: Key, db: DB):
    mutation = await begin_mutation(db, staff.id, "support_question_answered", key, question_id, payload)
    if mutation.cached is not None:
        return mutation.cached
    result = await db.scalar(
        text("""
        UPDATE support_questions SET answer=:answer, answered_by=:staff, answered_at=clock_timestamp()
        WHERE id=:id AND answered_at IS NULL RETURNING id
        """),
        {"id": question_id, "answer": payload.text, "staff": staff.id},
    )
    if result is None:
        if await db.scalar(text("SELECT id FROM support_questions WHERE id=:id"), {"id": question_id}):
            raise denied(
                409, "question_answered", "На вопрос уже ответили. Ответ доступен во вкладке «С ответом»."
            )
        raise denied(404, "question_not_found", "Вопрос не найден.")
    await log_question(db, staff.id, result, "support_question_answered")
    receipt = Receipt(id=result)
    await mutation.remember(receipt)
    return receipt
