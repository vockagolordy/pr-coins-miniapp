"""Store the Telegram username from the latest verified launch."""

from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade():
    op.execute(
        "ALTER TABLE users ADD COLUMN telegram_username text, ADD COLUMN telegram_username_seen_at timestamptz"
    )


def downgrade():
    op.execute("ALTER TABLE users DROP COLUMN telegram_username, DROP COLUMN telegram_username_seen_at")
