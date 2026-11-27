import re
from datetime import datetime
from math import ceil
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text

from apps.api.auth import DB, denied
from apps.api.awards import (
    ID,
    Cursor,
    Limit,
    Participant,
    PathID,
    Reason,
    Staff,
    participant_row,
    require_unblocked,
)
from apps.api.idempotency import Key, begin_mutation
from packages.db.ledger import queue_post_notice, record_user_action

router = APIRouter(prefix="/api/v1", tags=["Publications"])
Kind = Literal["clip", "story"]
PUBLICATION_TYPES = {"clip": {"clip", "wall"}, "story": {"story"}}
PENDING_LIMIT = 10
HOURLY_LIMIT = 20


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    url: str = Field(min_length=1, max_length=2048)
    previous_id: ID | None = None


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    reason: Reason | None = None

    @model_validator(mode="after")
    def require_reason(self):
        if self.decision == "reject" and not self.reason:
            raise ValueError("A rejection requires a reason")
        return self


class Post(BaseModel):
    id: int
    user_id: int
    kind: Kind
    reward: int
    url: str
    publication_key: str
    status: Literal["pending", "approved", "rejected", "duplicate", "cancelled"]
    submitted_at: datetime
    previous_id: int | None
    reviewed_at: datetime | None
    reviewed_by: int | None
    reason: str | None
    cancelled_at: datetime | None
    cancel_reason: str | None


class QueueEntry(Post):
    full_name: str
    telegram_id: int


def publication_key(kind, url):
    expected = "ВК Клип или пост ВКонтакте" if kind == "clip" else "сторис ВКонтакте"
    error = denied(422, "invalid_publication", f"Нужна ссылка на {expected}.")
    try:
        link = urlsplit(url)
    except ValueError:
        raise error from None
    if (
        link.scheme not in {"http", "https"}
        or link.netloc.lower() not in {"vk.com", "www.vk.com", "m.vk.com", "vk.ru", "www.vk.ru", "m.vk.ru"}
        or any(ord(c) < 33 for c in url)
    ):
        raise error
    target = link.path.strip("/")
    query = parse_qs(link.query, keep_blank_values=True)
    values = query.get("z", []) + query.get("w", [])
    if values:
        if len(values) != 1 or re.fullmatch(r"(?:clip|story)-?[0-9]+_[0-9]+", target):
            raise error
        target = values[0].split("/", 1)[0]
    match = re.fullmatch(r"(clip|story|wall)-?[1-9][0-9]*_[1-9][0-9]*", target)
    if not match or match[1] not in PUBLICATION_TYPES[kind]:
        raise error
    return target


async def accepts_at(db, received, kind="clip"):
    return await db.scalar(
        text("""
        SELECT EXISTS (
            SELECT FROM post_windows
            WHERE starts_at <= :received AND :received < COALESCE(
                CASE WHEN :kind='story' THEN story_ends_at ELSE clip_ends_at END,
                ends_at
            )
        )
    """),
        {"received": received, "kind": kind},
    )


@router.get("/me/posts/windows")
async def windows(profile: Participant, db: DB):
    return (
        (
            await db.execute(
                text("""
                    SELECT starts_at, ends_at,
                           COALESCE(story_ends_at, ends_at) AS story_ends_at,
                           COALESCE(clip_ends_at, ends_at) AS clip_ends_at
                    FROM post_windows ORDER BY starts_at
                """)
            )
        )
        .mappings()
        .all()
    )


@router.post("/me/posts", response_model=Post, status_code=201)
async def submit(payload: Submission, request: Request, profile: Participant, key: Key, db: DB):
    mutation = await begin_mutation(db, profile.id, "submit_post", key, None, payload)
    if mutation.cached is not None:
        return mutation.cached
    require_unblocked(await participant_row(db, profile.id, lock=True))
    params = dict(
        payload.model_dump(),
        uid=profile.id,
        received=request.state.body_received_at,
        publication=publication_key(payload.kind, payload.url),
    )
    if not await accepts_at(db, params["received"], payload.kind):
        raise denied(409, "submissions_closed", "Приём публикаций закрыт.")
    if payload.previous_id is not None:
        previous = await db.scalar(
            text("""
            SELECT status FROM post_requests WHERE id=:previous_id AND user_id=:uid
        """),
            params,
        )
        if previous not in {"cancelled", "rejected", "duplicate"}:
            raise denied(409, "invalid_previous_request", "Предыдущая заявка недоступна для исправления.")
    pending = (
        (
            await db.execute(
                text("""
        SELECT * FROM post_requests WHERE user_id=:uid AND status='pending'
        AND publication_key=:publication ORDER BY id LIMIT 1
    """),
                params,
            )
        )
        .mappings()
        .one_or_none()
    )
    if pending is not None:
        return Post.model_validate(pending)
    if (
        await db.scalar(
            text("""
        SELECT count(*) FROM post_requests WHERE user_id=:uid AND status='pending'
    """),
            params,
        )
        >= PENDING_LIMIT
    ):
        raise denied(409, "pending_limit", "У вас 10 заявок на проверке. Дождитесь решения модератора.")
    retry_after = await db.scalar(
        text("""
        SELECT extract(epoch FROM submitted_at + interval '1 hour' - clock_timestamp())
        FROM post_requests WHERE user_id=:uid AND submitted_at>clock_timestamp()-interval '1 hour'
        ORDER BY submitted_at DESC OFFSET :offset LIMIT 1
    """),
        {**params, "offset": HOURLY_LIMIT - 1},
    )
    if retry_after is not None:
        raise HTTPException(
            429,
            {"code": "submission_rate", "message": "Лимит — 20 новых заявок в час."},
            headers={"Retry-After": str(max(1, ceil(retry_after)))},
        )
    row = (
        (
            await db.execute(
                text("""
        INSERT INTO post_requests(user_id,kind,url,publication_key,reward,previous_id,submitted_at)
        SELECT :uid,:kind,:url,:publication,CASE WHEN :kind='clip' THEN clip_reward ELSE story_reward END,
               :previous_id,:received FROM event_settings WHERE id=1 RETURNING *
    """),
                params,
            )
        )
        .mappings()
        .one()
    )
    post = Post.model_validate(row)
    await record_user_action(
        db,
        user_id=profile.id,
        actor_id=profile.id,
        action="submit_post",
        reason="Публикация отправлена на проверку",
        post_request_id=post.id,
        new_values=post.model_dump(mode="json"),
    )
    await mutation.remember(post)
    return post


@router.get("/staff/posts", response_model=list[QueueEntry])
async def queue(staff: Staff, db: DB, after_id: Cursor = None, limit: Limit = 50):
    rows = await db.execute(
        text("""
        SELECT p.*,u.full_name,u.telegram_id FROM post_requests p JOIN users u ON u.id=p.user_id
        WHERE p.status='pending' AND p.id>:after ORDER BY p.id LIMIT :limit
    """),
        {"after": after_id or 0, "limit": limit},
    )
    return rows.mappings().all()


@router.post("/staff/posts/{post_id}/decision", response_model=Post)
async def decide(post_id: PathID, payload: Decision, staff: Staff, key: Key, db: DB):
    mutation = await begin_mutation(db, staff.id, "review_post", key, post_id, payload)
    if mutation.cached is not None:
        return mutation.cached
    params = {"id": post_id, "actor": staff.id}
    uid = await db.scalar(text("SELECT user_id FROM post_requests WHERE id=:id"), params)
    if uid is None:
        raise denied(404, "post_not_found", "Заявка не найдена.")
    recipient = await participant_row(db, uid, lock=True)
    row = (
        (await db.execute(text("SELECT * FROM post_requests WHERE id=:id FOR UPDATE"), params))
        .mappings()
        .one()
    )
    before = Post.model_validate(row)
    if before.status != "pending":
        raise HTTPException(
            409,
            {
                "code": "already_reviewed",
                "message": "Заявка уже обработана.",
                "post": before.model_dump(mode="json"),
            },
        )
    status, reason = "rejected", payload.reason
    tid = None
    if payload.decision == "approve":
        require_unblocked(recipient)
        params.update(publication=before.publication_key, uid=uid)
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:publication,1))"), params)
        if await db.scalar(
            text("""
            SELECT EXISTS(SELECT FROM post_requests WHERE publication_key=:publication AND status='approved')
        """),
            params,
        ):
            status, reason = "duplicate", "Публикация уже засчитана."
        elif before.kind == "story" and await db.scalar(
            text("""
            SELECT count(*) >= (SELECT story_limit FROM event_settings WHERE id=1)
            FROM post_requests WHERE user_id=:uid AND kind='story' AND status='approved'
        """),
            params,
        ):
            reason = "Достигнут лимит засчитанных сторис."
        else:
            status, reason = "approved", None
            tid = await db.scalar(
                text("""
                INSERT INTO point_transactions(id,user_id,amount,source,post_request_id,author_id)
                OVERRIDING SYSTEM VALUE SELECT history_id,user_id,reward,'post',id,:actor
                FROM post_requests WHERE id=:id RETURNING id
            """),
                params,
            )
    updated = (
        (
            await db.execute(
                text("""
        UPDATE post_requests SET status=:status,reason=:reason,reviewed_at=now(),reviewed_by=:actor
        WHERE id=:id RETURNING *
    """),
                dict(params, status=status, reason=reason),
            )
        )
        .mappings()
        .one()
    )
    post = Post.model_validate(updated)
    await record_user_action(
        db,
        user_id=uid,
        actor_id=staff.id,
        action="review_post",
        reason=reason or "Публикация одобрена",
        transaction_id=tid,
        post_request_id=post.id,
        old_values=before.model_dump(mode="json"),
        new_values=post.model_dump(mode="json"),
    )
    message = f"Одобрено. Начислено баллов: {post.reward}." if tid else reason
    await queue_post_notice(db, post.id, uid, status, message)
    await mutation.remember(post)
    return post
