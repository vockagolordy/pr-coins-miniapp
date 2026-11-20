import asyncio
import logging

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


async def deliver_one(engine, bot):
    async with engine.begin() as db:
        notice = (
            (
                await db.execute(
                    text("""
            SELECT id,chat_id,message,attempts FROM post_notices n
            WHERE finished_at IS NULL AND next_attempt <= now()
              AND NOT EXISTS (SELECT FROM post_notices earlier WHERE earlier.post_request_id=n.post_request_id
                              AND earlier.id<n.id AND earlier.finished_at IS NULL)
            ORDER BY next_attempt,id LIMIT 1 FOR UPDATE SKIP LOCKED
        """)
                )
            )
            .mappings()
            .one_or_none()
        )
        if notice is None:
            return False
        delivered = None
        delay = min(3600, 5 * 2 ** min(notice["attempts"], 10))
        try:
            message = notice["message"]
            if len(message) > 2000:
                message = message[:1950] + "… Полная причина доступна в истории."
            await bot.send_message(notice["chat_id"], message, request_timeout=10)
            delivered = True
        except TelegramRetryAfter as exc:
            delay = max(1, exc.retry_after)
        except TelegramForbiddenError, TelegramBadRequest:
            delivered = False
        except TelegramAPIError, TimeoutError, OSError:
            pass
        await db.execute(
            text("""
            UPDATE post_notices SET attempts=attempts+1,delivered=CAST(:delivered AS boolean),
                finished_at=CASE WHEN CAST(:delivered AS boolean) IS NULL THEN NULL ELSE now() END,
                next_attempt=now()+make_interval(secs=>:delay) WHERE id=:id
        """),
            {"id": notice["id"], "delivered": delivered, "delay": delay},
        )
    return True


async def deliver_notices(engine, bot):
    while True:
        try:
            if await deliver_one(engine, bot):
                continue
        except SQLAlchemyError, OSError:
            logger.exception("Publication notification storage unavailable")
        await asyncio.sleep(3)
