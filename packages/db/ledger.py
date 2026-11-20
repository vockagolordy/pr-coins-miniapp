import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


async def queue_post_notice(db, post_id, uid, status, message):
    await db.execute(
        text("""
        INSERT INTO post_notices(post_request_id,status,chat_id,message)
        SELECT :post,:status,telegram_id,:message FROM users WHERE id=:uid
    """),
        {"post": post_id, "status": status, "uid": uid, "message": f"Заявка №{post_id}. {message}"},
    )


async def record_user_action(
    connection: AsyncConnection,
    *,
    user_id: int,
    actor_id: int | None,
    action: str,
    reason: str,
    transaction_id: int | None = None,
    post_request_id: int | None = None,
    old_values: dict | None = None,
    new_values: dict | None = None,
) -> None:
    """Append linked events within the caller's business transaction."""
    await connection.execute(
        text("""
        WITH event AS (
            INSERT INTO user_logs (user_id, actor_id, event, reason)
            VALUES (:user_id, :actor_id, :action, :reason)
            RETURNING id
        )
        INSERT INTO audit_log (actor_id, action, object_type, object_id, reason,
                               user_log_id, transaction_id, post_request_id, old_values, new_values)
        SELECT :actor_id, :action, 'user', :user_id, :reason, id, :transaction_id, :post_request_id,
               CAST(:old AS jsonb), CAST(:new AS jsonb) FROM event
    """),
        {
            "user_id": user_id,
            "actor_id": actor_id,
            "action": action,
            "reason": reason,
            "transaction_id": transaction_id,
            "post_request_id": post_request_id,
            "old": json.dumps(old_values) if old_values is not None else None,
            "new": json.dumps(new_values) if new_values is not None else None,
        },
    )
