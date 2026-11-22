"""Support attendance credited from a question and separate story deadlines."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.execute("ALTER TABLE point_transactions DROP CONSTRAINT point_transactions_source_check")
    op.execute("""
        ALTER TABLE point_transactions ADD CONSTRAINT point_transactions_source_check
        CHECK (source IN ('manual','qr','post') OR (source='attendance' AND activity_id IS NOT NULL))
    """)
    op.execute("""
        ALTER TABLE post_windows ADD COLUMN story_ends_at timestamptz
        CHECK (story_ends_at > starts_at AND story_ends_at <= ends_at)
    """)
    op.execute("""
        UPDATE post_windows SET story_ends_at='2026-12-01 13:00+03'
        WHERE starts_at='2026-12-01 11:00+03' AND ends_at='2026-12-01 14:00+03'
    """)


def downgrade():
    op.execute("ALTER TABLE point_transactions DROP CONSTRAINT point_transactions_source_check")
    op.execute("""
        ALTER TABLE point_transactions ADD CONSTRAINT point_transactions_source_check
        CHECK (source IN ('manual','qr','post'))
    """)
    op.execute("ALTER TABLE post_windows DROP COLUMN story_ends_at")
