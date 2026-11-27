"""Allow a restricted reset of an unused participant role."""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    op.execute("""
        CREATE FUNCTION public.protect_user_identity() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF OLD.telegram_id = NEW.telegram_id
               AND OLD.role = 'participant' AND NEW.role IS NULL
               AND NEW.registered_at IS NULL AND NEW.full_name IS NULL
               AND current_user = (SELECT pg_get_userbyid(relowner) FROM pg_class WHERE oid = TG_RELID)
            THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Operation prohibited on %', TG_TABLE_NAME USING ERRCODE = '23514';
        END
        $$
    """)
    op.execute("DROP TRIGGER fixed_identity ON public.users")
    op.execute("""
        CREATE TRIGGER fixed_identity BEFORE UPDATE ON public.users FOR EACH ROW
        WHEN (OLD.telegram_id <> NEW.telegram_id OR (OLD.role IS NOT NULL AND OLD.role IS DISTINCT FROM NEW.role))
        EXECUTE FUNCTION public.protect_user_identity()
    """)
    op.execute("""
        CREATE FUNCTION public.reset_participant_role(admin_id bigint, participant_id bigint) RETURNS text
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            participant_role text;
            participant_blocked boolean;
        BEGIN
            PERFORM 1 FROM public.users
            WHERE id = admin_id AND role = 'admin' AND registered_at IS NOT NULL AND NOT access_disabled
            FOR NO KEY UPDATE;
            IF NOT FOUND THEN
                RETURN 'forbidden';
            END IF;

            SELECT role, blocked INTO participant_role, participant_blocked
            FROM public.users WHERE id = participant_id FOR UPDATE;
            IF participant_role IS DISTINCT FROM 'participant' THEN
                RETURN 'not_found';
            END IF;
            IF participant_blocked THEN
                RETURN 'blocked';
            END IF;
            IF EXISTS (SELECT FROM public.point_transactions WHERE user_id = participant_id)
               OR EXISTS (SELECT FROM public.post_requests WHERE user_id = participant_id)
               OR EXISTS (SELECT FROM public.support_questions WHERE user_id = participant_id)
               OR EXISTS (SELECT FROM public.team_requests WHERE user_id = participant_id
                          AND status IN ('pending', 'approved'))
            THEN
                RETURN 'has_history';
            END IF;

            UPDATE public.users SET role = NULL, registered_at = NULL, full_name = NULL
            WHERE id = participant_id;
            RETURN 'reset';
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.reset_participant_role(bigint, bigint) FROM PUBLIC")


def downgrade():
    op.execute("DROP FUNCTION public.reset_participant_role(bigint, bigint)")
    op.execute("DROP TRIGGER fixed_identity ON public.users")
    op.execute("DROP FUNCTION public.protect_user_identity()")
    op.execute("""
        CREATE TRIGGER fixed_identity BEFORE UPDATE ON public.users FOR EACH ROW
        WHEN (OLD.telegram_id <> NEW.telegram_id OR (OLD.role IS NOT NULL AND OLD.role IS DISTINCT FROM NEW.role))
        EXECUTE FUNCTION public.deny_change()
    """)
