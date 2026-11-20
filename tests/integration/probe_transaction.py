"""Run with python -m tests.integration.probe_transaction against local PostgreSQL."""

import asyncio

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from packages.db.connection import create_engine


async def verify():
    engine = create_engine()
    try:
        async with engine.connect() as db:
            async with db.begin():
                await db.execute(text("CREATE TEMP TABLE awards (id integer PRIMARY KEY)"))
                await db.execute(
                    text(
                        "CREATE TEMP TABLE journal (award_id integer REFERENCES awards, reason text NOT NULL)"
                    )
                )
            async with db.begin():
                await db.execute(text("INSERT INTO awards VALUES (1)"))
                await db.execute(text("INSERT INTO journal VALUES (1, 'probe')"))

            try:
                async with db.begin():
                    await db.execute(text("INSERT INTO awards VALUES (2)"))
                    await db.execute(text("INSERT INTO journal VALUES (2, NULL)"))
            except IntegrityError as exc:
                if exc.orig.sqlstate != "23502":
                    raise
            else:
                raise AssertionError("Expected the journal constraint to reject NULL")

            assert (await db.scalars(text("SELECT id FROM awards"))).all() == [1]
            assert (await db.scalars(text("SELECT award_id FROM journal"))).all() == [1]
            assert await db.scalar(text("SHOW timezone")) == "Europe/Moscow"
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(verify())
    print("Transaction commit, journal rollback and time zone verified.")
