from sqlalchemy import text


async def snapshot(db):
    row = (
        (
            await db.execute(
                text("""
        WITH totals AS (
            SELECT t.user_id, sum(amount) AS balance,
                count(*) FILTER (WHERE p.kind='clip') AS clips,
                count(*) FILTER (WHERE p.kind='story') AS stories
            FROM point_transactions t LEFT JOIN post_requests p ON p.id=t.post_request_id
            WHERE t.status='completed' GROUP BY t.user_id
        ), by_activity AS (
            SELECT user_id, activity_id, sum(amount) AS points FROM point_transactions
            WHERE status='completed' AND activity_id IS NOT NULL GROUP BY user_id,activity_id
        ), breakdown AS (
            SELECT user_id,jsonb_object_agg(activity_id,points) AS points FROM by_activity GROUP BY user_id
        ), participants AS (
            SELECT u.id,u.full_name,u.telegram_id,u.blocked,coalesce(t.balance,0) AS balance,
                   coalesce(t.clips,0) AS clips,coalesce(t.stories,0) AS stories,
                   coalesce(b.points,'{}'::jsonb) AS points
            FROM users u LEFT JOIN totals t ON t.user_id=u.id LEFT JOIN breakdown b ON b.user_id=u.id
            WHERE u.role='participant' AND u.registered_at IS NOT NULL
        )
        SELECT statement_timestamp() AS recorded_at,
               coalesce((SELECT jsonb_agg(p ORDER BY p.balance DESC,p.id) FROM participants p),'[]') AS participants,
               coalesce((SELECT jsonb_agg(jsonb_build_object('id',id,'title',title) ORDER BY id)
                         FROM activities),'[]') AS activities
    """)
            )
        )
        .mappings()
        .one()
    )
    return row["recorded_at"], {"participants": row["participants"], "activities": row["activities"]}
