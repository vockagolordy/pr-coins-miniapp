"""Store participant questions and staff replies."""

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade():
    op.execute("""
        CREATE TABLE support_questions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            user_id bigint NOT NULL REFERENCES users,
            question text NOT NULL CHECK (length(btrim(question)) BETWEEN 1 AND 2000),
            created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
            answer text CHECK (length(btrim(answer)) BETWEEN 1 AND 2000),
            answered_by bigint REFERENCES users,
            answered_at timestamptz,
            read_at timestamptz,
            CHECK (
                (answer IS NULL AND answered_by IS NULL AND answered_at IS NULL)
                OR (answer IS NOT NULL AND answered_by IS NOT NULL
                    AND answered_at IS NOT NULL AND answered_at >= created_at)
            ),
            CHECK (read_at IS NULL OR (answered_at IS NOT NULL AND read_at >= answered_at))
        )
    """)
    op.execute("CREATE INDEX support_questions_user ON support_questions(user_id,id DESC)")


def downgrade():
    op.execute("DROP TABLE support_questions")
