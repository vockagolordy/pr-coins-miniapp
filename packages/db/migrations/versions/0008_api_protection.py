"""Track consumed Telegram launches and index publication quotas."""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.execute("""CREATE TABLE telegram_launches (
        fingerprint bytea PRIMARY KEY, expires_at timestamptz NOT NULL, session_hash bytea NOT NULL
    )""")
    op.execute("CREATE INDEX telegram_launch_expiry ON telegram_launches(expires_at)")
    op.execute(
        "CREATE INDEX publication_pending_user ON post_requests(user_id,publication_key) WHERE status='pending'"
    )
    op.execute("CREATE INDEX publication_recent_user ON post_requests(user_id,submitted_at DESC)")


def downgrade():
    op.execute("DROP INDEX publication_recent_user, publication_pending_user")
    op.execute("DROP TABLE telegram_launches")
