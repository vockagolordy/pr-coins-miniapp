"""Enforce contest eligibility and protect blocked accounts from new awards."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.execute("""
        CREATE VIEW contest_participants WITH (security_invoker=true) AS
        SELECT id,full_name,registered_at FROM users
        WHERE role='participant' AND registered_at IS NOT NULL AND NOT blocked
    """)
    op.execute("""
        CREATE FUNCTION reject_blocked_recipient() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (SELECT blocked FROM users WHERE id=NEW.user_id FOR UPDATE) THEN
                RAISE EXCEPTION 'Participant blocked' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$
    """)
    for table in ("point_transactions", "post_requests"):
        op.execute(
            f"CREATE TRIGGER block_check BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION reject_blocked_recipient()"
        )


def downgrade():
    for table in ("point_transactions", "post_requests"):
        op.execute(f"DROP TRIGGER block_check ON {table}")
    op.execute("DROP FUNCTION reject_blocked_recipient()")
    op.execute("DROP VIEW contest_participants")
