"""Keep a single immutable final snapshot for the event."""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.execute("ALTER TABLE contest_results ADD COLUMN export_snapshot jsonb")
    op.execute(
        "CREATE UNIQUE INDEX single_contest_final ON contest_results ((true)) WHERE export_snapshot IS NOT NULL"
    )
    op.execute(
        "CREATE TRIGGER immutable_result BEFORE UPDATE OR DELETE OR TRUNCATE ON contest_results FOR EACH STATEMENT EXECUTE FUNCTION deny_change()"
    )


def downgrade():
    op.execute("DROP TRIGGER immutable_result ON contest_results")
    op.execute("DROP INDEX single_contest_final")
    op.execute("ALTER TABLE contest_results DROP COLUMN export_snapshot")
