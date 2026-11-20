"""Run once on a disposable database containing event_fixture.sql, as the runtime login."""

import asyncio

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from packages.db.connection import create_engine
from packages.db.ledger import record_user_action


async def verify():
    engine = create_engine()

    async def rejected(statement, state, params=None):
        try:
            async with engine.begin() as db:
                await db.execute(text(statement), params or {})
        except DBAPIError as exc:
            if exc.orig.sqlstate != state:
                raise
        else:
            raise AssertionError(f"Expected SQLSTATE {state}: {statement}")

    try:
        async with engine.connect() as db:
            uid = await db.scalar(text("SELECT id FROM users WHERE telegram_id=990004"))
            actor = await db.scalar(text("SELECT id FROM users WHERE telegram_id=990002"))
            activity = await db.scalar(text("SELECT activity_id FROM qr_codes WHERE code='demo-visit'"))
        params = {"uid": uid, "actor": actor, "activity": activity}
        insert = """
            INSERT INTO point_transactions(user_id, author_id, source, reason, amount, activity_id,
                                           activity_name_snapshot)
            VALUES (:uid,:actor,'manual','stage 5',10,:activity,'Посещение') RETURNING id
        """

        async def award(bad_log=False):
            async with engine.begin() as db:
                tid = await db.scalar(text(insert), params)
                await record_user_action(
                    db,
                    user_id=uid,
                    actor_id=actor,
                    action="manual_award",
                    reason="stage 5",
                    transaction_id=-1 if bad_log else tid,
                )
                return tid

        try:
            await award(bad_log=True)
        except DBAPIError as exc:
            assert exc.orig.sqlstate == "23503"
        else:
            raise AssertionError("Expected journal FK violation")
        async with engine.connect() as db:
            assert await db.scalar(text("SELECT count(*) FROM point_transactions")) == 0
            assert await db.scalar(text("SELECT count(*) FROM user_logs WHERE event='manual_award'")) == 0

        results = await asyncio.gather(award(), award(), return_exceptions=True)
        failures = [r for r in results if isinstance(r, DBAPIError)]
        assert len(failures) == 1 and failures[0].orig.sqlstate == "23505", results
        (winner,) = [r for r in results if isinstance(r, int)]
        async with engine.begin() as db:
            await db.execute(
                text("""
                UPDATE point_transactions SET status='cancelled',cancelled_at=now(),
                    cancelled_by=:actor,cancel_reason='Correction' WHERE id=:id
            """),
                {"actor": actor, "id": winner},
            )
            await record_user_action(
                db,
                user_id=uid,
                actor_id=actor,
                action="cancel_award",
                reason="Correction",
                transaction_id=winner,
            )

        await rejected(
            """
            INSERT INTO point_transactions(user_id,source,amount,activity_id,activity_name_snapshot,
                                           qr_id,qr_starts_at,qr_ends_at)
            SELECT :uid,'qr',10,activity_id,'Visit',id,now(),now()+interval '5 minutes'
            FROM qr_codes WHERE code='demo-visit'
        """,
            "23514",
            params,
        )
        await award()
        await rejected("UPDATE users SET role='admin' WHERE id=:uid", "23514", params)
        await rejected("UPDATE qr_codes SET activity_id=NULL WHERE code='demo-visit'", "23514")
        for value in ("0", "-1", "1.5"):
            await rejected("UPDATE activities SET reward=" + value, "23514")
        for table in ("audit_log", "user_logs"):
            await rejected(f"DELETE FROM {table}", "42501")
            await rejected(f"UPDATE {table} SET reason='edited'", "42501")
            await rejected(f"TRUNCATE {table}", "42501")
        await rejected("INSERT INTO users(telegram_id,role) VALUES(990004,'participant')", "23505")
        await rejected(insert, "23514", {**params, "uid": actor})
        await rejected(
            insert.replace(":uid", "(SELECT id FROM users WHERE telegram_id=990005)"), "23514", params
        )
        async with engine.connect() as db:
            assert (
                await db.scalar(text("SELECT sum(amount) FROM point_transactions WHERE status='completed'"))
                == 10
            )
            assert (
                await db.scalar(
                    text(
                        "SELECT count(*) FROM audit_log WHERE user_log_id IS NOT NULL AND transaction_id IS NOT NULL"
                    )
                )
                == 3
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(verify())
    print("Schema constraints, restricted permissions, concurrent awards and atomic journals verified.")
