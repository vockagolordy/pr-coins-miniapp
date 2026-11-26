"""Separate identity, event role and staff access."""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.execute("ALTER TABLE users ALTER COLUMN role DROP NOT NULL")
    op.execute("ALTER TABLE users ADD COLUMN access_disabled boolean NOT NULL DEFAULT false")
    op.execute(
        "ALTER TABLE users ADD CONSTRAINT registered_has_role CHECK (registered_at IS NULL OR role IS NOT NULL)"
    )
    op.execute("""ALTER TABLE users ADD CHECK (
        NOT access_disabled OR (role IS NOT NULL AND role IN ('organizer','volunteer','admin')))""")
    op.execute("DROP TRIGGER fixed_identity ON users")
    op.execute("""
        WITH drafts AS (
            UPDATE users u SET role=NULL
            WHERE role='participant' AND registered_at IS NULL AND NOT blocked
              AND NOT EXISTS (SELECT FROM point_transactions WHERE user_id=u.id)
              AND NOT EXISTS (SELECT FROM post_requests WHERE user_id=u.id)
            RETURNING id
        ), events AS (
            INSERT INTO user_logs(user_id,event,reason)
            SELECT id,'draft_role_reset','Незавершённая регистрация до введения заявок команды' FROM drafts
            RETURNING id,user_id,reason
        )
        INSERT INTO audit_log(action,object_type,object_id,user_log_id,reason)
        SELECT 'draft_role_reset','user',user_id,id,reason FROM events
    """)
    op.execute("""CREATE TRIGGER fixed_identity BEFORE UPDATE ON users FOR EACH ROW WHEN (
        OLD.telegram_id <> NEW.telegram_id OR (OLD.role IS NOT NULL AND OLD.role IS DISTINCT FROM NEW.role))
        EXECUTE FUNCTION deny_change()""")
    op.execute("""CREATE TABLE team_requests (
        code text PRIMARY KEY DEFAULT upper(left(replace(gen_random_uuid()::text,'-',''),12)),
        user_id bigint NOT NULL REFERENCES users,
        full_name text NOT NULL, requested_role text NOT NULL CHECK(requested_role IN ('volunteer','organizer')),
        status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','withdrawn')),
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("CREATE UNIQUE INDEX pending_team_request ON team_requests(user_id) WHERE status='pending'")
    op.execute("CREATE INDEX team_request_history ON team_requests(user_id,created_at DESC)")


def downgrade():
    # An older API would silently restore access to suspended staff.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM users WHERE access_disabled) OR EXISTS (SELECT FROM team_requests) THEN
            RAISE EXCEPTION 'Rollback requires an explicit recovery plan for staff access and requests';
        END IF;
    END $$""")
    op.execute("DROP TABLE team_requests")
    op.execute("UPDATE users SET role='participant' WHERE role IS NULL")
    op.execute("DROP TRIGGER fixed_identity ON users")
    op.execute("""CREATE TRIGGER fixed_identity BEFORE UPDATE ON users FOR EACH ROW WHEN (
        OLD.telegram_id <> NEW.telegram_id OR OLD.role <> NEW.role) EXECUTE FUNCTION deny_change()""")
    op.execute("ALTER TABLE users ALTER COLUMN role SET NOT NULL")
    op.execute("ALTER TABLE users DROP COLUMN access_disabled")
    op.execute("ALTER TABLE users DROP CONSTRAINT registered_has_role")
