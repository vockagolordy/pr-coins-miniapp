"""Allow program items with a date or start time only."""

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.execute("""
        ALTER TABLE program_items
        ALTER COLUMN ends_at DROP NOT NULL,
        ADD COLUMN date_only boolean NOT NULL DEFAULT false,
        ADD CONSTRAINT program_items_date_only CHECK (
            NOT date_only OR (ends_at IS NULL
                AND CAST(starts_at AT TIME ZONE 'Europe/Moscow' AS time) = TIME '00:00')
        )
    """)


def downgrade():
    op.execute("""
        ALTER TABLE program_items
        DROP CONSTRAINT program_items_date_only,
        DROP COLUMN date_only,
        ALTER COLUMN ends_at SET NOT NULL
    """)
