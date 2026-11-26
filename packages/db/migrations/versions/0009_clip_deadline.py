"""Support a separate deadline for clip submissions."""

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    op.execute("""
        ALTER TABLE post_windows ADD COLUMN clip_ends_at timestamptz
        CHECK (clip_ends_at > starts_at AND clip_ends_at <= ends_at)
    """)
    op.execute("""
        UPDATE post_windows SET clip_ends_at='2026-12-01 13:00+03'
        WHERE starts_at='2026-12-01 11:00+03' AND ends_at='2026-12-01 14:00+03'
    """)


def downgrade():
    op.execute("ALTER TABLE post_windows DROP COLUMN clip_ends_at")
