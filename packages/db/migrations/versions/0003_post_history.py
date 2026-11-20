"""Reserve stable ledger cursors for publication requests."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("ALTER TABLE post_requests ADD COLUMN history_id bigint")
    op.execute("""
        UPDATE post_requests p SET history_id=t.id
        FROM point_transactions t WHERE t.post_request_id=p.id
    """)
    op.execute("""
        ALTER TABLE post_requests ALTER COLUMN history_id
        SET DEFAULT nextval('point_transactions_id_seq')
    """)
    op.execute("UPDATE post_requests SET history_id=DEFAULT WHERE history_id IS NULL")
    op.execute("ALTER TABLE post_requests ALTER COLUMN history_id SET NOT NULL, ADD UNIQUE(history_id)")
    op.execute("""
        CREATE TABLE post_notices (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            post_request_id bigint NOT NULL REFERENCES post_requests,
            status text NOT NULL, chat_id bigint NOT NULL, message text NOT NULL,
            next_attempt timestamptz NOT NULL DEFAULT now(), attempts integer NOT NULL DEFAULT 0,
            finished_at timestamptz, delivered boolean, UNIQUE(post_request_id,status)
        )
    """)
    op.execute("CREATE INDEX pending_post_notices ON post_notices(next_attempt,id) WHERE finished_at IS NULL")


def downgrade():
    op.execute("DROP TABLE post_notices")
    op.execute("ALTER TABLE post_requests DROP COLUMN history_id")
