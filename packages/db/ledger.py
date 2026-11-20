from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


async def record_user_action(
    connection: AsyncConnection, *, user_id: int, actor_id: int | None, action: str,
    reason: str, transaction_id: int | None = None, post_request_id: int | None = None,
) -> None:
    """Append linked events within the caller's business transaction."""
    await connection.execute(text("""
        WITH event AS (
            INSERT INTO user_logs (user_id, actor_id, event, reason)
            VALUES (:user_id, :actor_id, :action, :reason)
            RETURNING id
        )
        INSERT INTO audit_log (actor_id, action, object_type, object_id, reason,
                               user_log_id, transaction_id, post_request_id)
        SELECT :actor_id, :action, 'user', :user_id, :reason, id, :transaction_id, :post_request_id
        FROM event
    """), dict(user_id=user_id, actor_id=actor_id, action=action, reason=reason,
               transaction_id=transaction_id, post_request_id=post_request_id))
