"""Create the event schema and ledger constraints."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute(
        "CREATE DOMAIN coin_amount AS numeric CHECK (VALUE >= 1 AND VALUE < 'Infinity'::numeric AND VALUE = trunc(VALUE))"
    )
    op.execute("""
        CREATE TABLE users (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            telegram_id bigint NOT NULL UNIQUE CHECK (telegram_id > 0),
            role text NOT NULL CHECK (role IN ('participant','volunteer','organizer','admin')),
            full_name text, blocked boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now(), registered_at timestamptz,
            CHECK (registered_at IS NULL OR (full_name IS NOT NULL AND btrim(full_name) <> ''))
        )
    """)
    op.execute("""
        CREATE TABLE event_settings (
            id smallint PRIMARY KEY CHECK (id = 1), title text NOT NULL, description text,
            starts_at timestamptz, ends_at timestamptz, CHECK (ends_at > starts_at),
            clip_reward coin_amount NOT NULL DEFAULT 5, story_reward coin_amount NOT NULL DEFAULT 1,
            story_limit integer NOT NULL DEFAULT 5 CHECK (story_limit > 0)
        )
    """)
    op.execute("""
        CREATE TABLE post_windows (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL CHECK (ends_at > starts_at),
            EXCLUDE USING gist (tstzrange(starts_at,ends_at,'[)') WITH &&)
        )
    """)
    op.execute("""
        CREATE TABLE program_items (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            title text NOT NULL, description text NOT NULL, location text NOT NULL, speaker text,
            starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL CHECK (ends_at > starts_at)
        )
    """)
    op.execute("""
        CREATE TABLE activities (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            program_item_id bigint REFERENCES program_items, kind text NOT NULL, title text NOT NULL,
            description text NOT NULL, reward coin_amount NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE qr_codes (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, code text NOT NULL UNIQUE,
            activity_id bigint UNIQUE REFERENCES activities, assigned_by bigint REFERENCES users, assigned_at timestamptz,
            status text NOT NULL DEFAULT 'free' CHECK (status IN ('free','closed','scheduled','open')),
            starts_at timestamptz, ends_at timestamptz,
            CHECK ((activity_id IS NULL AND assigned_by IS NULL AND assigned_at IS NULL AND status='free')
                OR (activity_id IS NOT NULL AND assigned_by IS NOT NULL AND assigned_at IS NOT NULL AND status <> 'free')),
            CHECK ((starts_at IS NULL) = (ends_at IS NULL) AND ends_at > starts_at),
            CHECK (status NOT IN ('scheduled','open') OR starts_at IS NOT NULL),
            UNIQUE (id, activity_id)
        )
    """)
    op.execute("""
        CREATE TABLE post_requests (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            user_id bigint NOT NULL REFERENCES users, kind text NOT NULL CHECK (kind IN ('clip','story')),
            reward coin_amount NOT NULL, url text NOT NULL, publication_key text NOT NULL,
            status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','duplicate','cancelled')),
            submitted_at timestamptz NOT NULL DEFAULT now(), reviewed_at timestamptz, reviewed_by bigint REFERENCES users,
            reason text, previous_id bigint, cancelled_at timestamptz, cancelled_by bigint REFERENCES users, cancel_reason text,
            UNIQUE (id,user_id), FOREIGN KEY (previous_id,user_id) REFERENCES post_requests(id,user_id),
            CHECK (previous_id IS NULL OR previous_id <> id),
            CHECK ((reviewed_at IS NOT NULL) = (status <> 'pending') AND (reviewed_by IS NOT NULL) = (status <> 'pending')),
            CHECK (status NOT IN ('rejected','duplicate') OR nullif(btrim(reason),'') IS NOT NULL),
            CHECK ((cancelled_at IS NOT NULL) = (status='cancelled') AND (cancelled_by IS NOT NULL) = (status='cancelled')
                   AND (nullif(btrim(cancel_reason),'') IS NOT NULL) = (status='cancelled'))
        )
    """)
    op.execute("""
        CREATE TABLE point_transactions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, user_id bigint NOT NULL REFERENCES users,
            amount coin_amount NOT NULL, source text NOT NULL CHECK (source IN ('qr','manual','post')),
            status text NOT NULL DEFAULT 'completed' CHECK (status IN ('completed','cancelled')),
            created_at timestamptz NOT NULL DEFAULT now(), activity_id bigint REFERENCES activities, activity_name_snapshot text,
            qr_id bigint, qr_starts_at timestamptz, qr_ends_at timestamptz,
            post_request_id bigint UNIQUE, author_id bigint REFERENCES users, reason text,
            cancelled_at timestamptz, cancelled_by bigint REFERENCES users, cancel_reason text,
            FOREIGN KEY(qr_id,activity_id) REFERENCES qr_codes(id,activity_id),
            FOREIGN KEY(post_request_id,user_id) REFERENCES post_requests(id,user_id),
            CHECK ((activity_id IS NULL) = (activity_name_snapshot IS NULL)),
            CHECK ((qr_id IS NOT NULL) = (source='qr') AND (qr_starts_at IS NOT NULL) = (source='qr')
                   AND (qr_ends_at IS NOT NULL) = (source='qr') AND qr_ends_at > qr_starts_at),
            CHECK ((post_request_id IS NOT NULL) = (source='post')),
            CHECK (source <> 'qr' OR activity_id IS NOT NULL), CHECK (source <> 'post' OR activity_id IS NULL),
            CHECK (source <> 'manual' OR (author_id IS NOT NULL AND nullif(btrim(reason),'') IS NOT NULL)),
            CHECK ((cancelled_at IS NOT NULL) = (status='cancelled') AND (cancelled_by IS NOT NULL) = (status='cancelled')
                   AND (nullif(btrim(cancel_reason),'') IS NOT NULL) = (status='cancelled'))
        )
    """)
    op.execute("""
        CREATE TABLE user_logs (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, user_id bigint NOT NULL REFERENCES users,
            actor_id bigint REFERENCES users, event text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            reason text, details jsonb NOT NULL DEFAULT '{}', corrects_id bigint REFERENCES user_logs,
            CHECK (corrects_id IS NULL OR (actor_id IS NOT NULL AND nullif(btrim(reason),'') IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE TABLE audit_log (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, actor_id bigint REFERENCES users,
            action text NOT NULL, object_type text NOT NULL, object_id bigint, created_at timestamptz NOT NULL DEFAULT now(),
            reason text, old_values jsonb, new_values jsonb, user_log_id bigint REFERENCES user_logs,
            post_request_id bigint REFERENCES post_requests, transaction_id bigint REFERENCES point_transactions,
            corrects_id bigint REFERENCES audit_log,
            CHECK (corrects_id IS NULL OR (actor_id IS NOT NULL AND nullif(btrim(reason),'') IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE TABLE sessions (
            token_hash bytea PRIMARY KEY, user_id bigint NOT NULL REFERENCES users,
            expires_at timestamptz NOT NULL, revoked_at timestamptz
        )
    """)
    op.execute("""
        CREATE TABLE idempotency_keys (
            user_id bigint NOT NULL REFERENCES users, action text NOT NULL, key text NOT NULL,
            request_hash bytea NOT NULL, result jsonb NOT NULL, PRIMARY KEY(user_id,action,key)
        )
    """)
    op.execute("""
        CREATE TABLE contest_results (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            recorded_at timestamptz NOT NULL DEFAULT now(), recorded_by bigint NOT NULL REFERENCES users,
            nomination text NOT NULL, candidates jsonb NOT NULL, winners jsonb NOT NULL,
            audit_id bigint NOT NULL REFERENCES audit_log
        )
    """)
    op.execute("INSERT INTO event_settings(id,title) VALUES (1,'Пиар-коины')")
    op.execute(
        "CREATE UNIQUE INDEX active_activity_award ON point_transactions(user_id,activity_id) WHERE status='completed' AND activity_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX lifetime_qr_award ON point_transactions(user_id,activity_id) WHERE source='qr'"
    )
    op.execute(
        "CREATE UNIQUE INDEX active_publication ON post_requests(publication_key) WHERE status='approved'"
    )
    op.execute("CREATE INDEX user_history ON point_transactions(user_id,created_at DESC)")
    op.execute("CREATE INDEX moderation_queue ON post_requests(status,submitted_at)")
    op.execute("CREATE INDEX activity_program ON activities(program_item_id)")
    op.execute("CREATE INDEX user_events ON user_logs(user_id,created_at DESC)")
    op.execute("CREATE INDEX object_events ON audit_log(object_type,object_id,created_at DESC)")
    op.execute("""
        CREATE FUNCTION deny_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Operation prohibited on %', TG_TABLE_NAME USING ERRCODE='23514';
        END $$
    """)
    op.execute(
        "CREATE TRIGGER protect_history BEFORE DELETE OR TRUNCATE ON event_settings FOR EACH STATEMENT EXECUTE FUNCTION deny_change()"
    )
    op.execute(
        "CREATE TRIGGER protect_history BEFORE DELETE OR TRUNCATE ON qr_codes FOR EACH STATEMENT EXECUTE FUNCTION deny_change()"
    )
    op.execute(
        "CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE OR TRUNCATE ON user_logs FOR EACH STATEMENT EXECUTE FUNCTION deny_change()"
    )
    op.execute(
        "CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log FOR EACH STATEMENT EXECUTE FUNCTION deny_change()"
    )
    op.execute(
        "CREATE TRIGGER protect_history BEFORE DELETE OR TRUNCATE ON point_transactions FOR EACH STATEMENT EXECUTE FUNCTION deny_change()"
    )
    op.execute(
        "CREATE TRIGGER protect_history BEFORE DELETE OR TRUNCATE ON users FOR EACH STATEMENT EXECUTE FUNCTION deny_change()"
    )
    op.execute(
        "CREATE TRIGGER fixed_identity BEFORE UPDATE ON users FOR EACH ROW WHEN (OLD.role <> NEW.role OR OLD.telegram_id <> NEW.telegram_id) EXECUTE FUNCTION deny_change()"
    )
    op.execute("""
        CREATE TRIGGER permanent_code BEFORE UPDATE ON qr_codes FOR EACH ROW WHEN
        (OLD.code <> NEW.code OR (OLD.activity_id IS NOT NULL AND
        (OLD.activity_id,OLD.assigned_by,OLD.assigned_at) IS DISTINCT FROM (NEW.activity_id,NEW.assigned_by,NEW.assigned_at)))
        EXECUTE FUNCTION deny_change()
    """)
    op.execute("""
        CREATE FUNCTION protect_award() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status <> 'completed' OR NEW.status <> 'cancelled'
               OR (to_jsonb(OLD) - ARRAY['status','cancelled_at','cancelled_by','cancel_reason'])
                  <> (to_jsonb(NEW) - ARRAY['status','cancelled_at','cancelled_by','cancel_reason']) THEN
                RAISE EXCEPTION 'Only cancellation is allowed' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER keep_award BEFORE UPDATE ON point_transactions FOR EACH ROW EXECUTE FUNCTION protect_award()"
    )
    op.execute("""
        CREATE FUNCTION check_recipient() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM 1 FROM users WHERE id=NEW.user_id AND role='participant' AND registered_at IS NOT NULL FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Registered participant required' USING ERRCODE='23514';
            END IF;
            IF TG_TABLE_NAME='point_transactions' THEN
                IF NEW.source='qr' AND EXISTS (
                    SELECT 1 FROM point_transactions WHERE user_id=NEW.user_id AND activity_id=NEW.activity_id
                ) THEN
                    RAISE EXCEPTION 'Activity previously credited' USING ERRCODE='23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER eligible_recipient BEFORE INSERT ON point_transactions FOR EACH ROW EXECUTE FUNCTION check_recipient()"
    )
    op.execute(
        "CREATE TRIGGER eligible_applicant BEFORE INSERT ON post_requests FOR EACH ROW EXECUTE FUNCTION check_recipient()"
    )


def downgrade():
    op.execute(
        "DROP TABLE contest_results, idempotency_keys, sessions, audit_log, user_logs, point_transactions, post_requests, qr_codes, activities, program_items, post_windows, event_settings, users"
    )
    op.execute("DROP FUNCTION deny_change(), protect_award(), check_recipient()")
    op.execute("DROP DOMAIN coin_amount")
