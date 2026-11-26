import asyncio
from pathlib import Path

from pydantic import TypeAdapter
from sqlalchemy import text

from apps.api.program import ProgramFields, ProgramRecord
from packages.db.connection import create_engine


async def load_program():
    source = Path(__file__).with_suffix(".json")
    entries = TypeAdapter(list[ProgramFields]).validate_json(source.read_bytes())
    engine = create_engine()
    try:
        async with engine.begin() as db:
            await db.execute(text("LOCK TABLE program_items IN SHARE ROW EXCLUSIVE MODE"))
            loaded = await db.scalar(
                text("""
                SELECT EXISTS (
                    SELECT FROM audit_log
                    WHERE action='forum_program_loaded' AND object_type='event' AND object_id=1
                )
                """)
            )
            if loaded:
                return 0

            for entry in entries:
                values = entry.model_dump()
                previous = (
                    (
                        await db.execute(
                            text("""
                            SELECT * FROM program_items
                            WHERE title=:title AND CAST(starts_at AT TIME ZONE 'Europe/Moscow' AS date)
                                = CAST(CAST(:starts_at AS timestamptz) AT TIME ZONE 'Europe/Moscow' AS date)
                            ORDER BY (starts_at=:starts_at) DESC, id LIMIT 1
                            """),
                            values,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if previous is None:
                    statement = """
                        INSERT INTO program_items(title,description,location,speaker,starts_at,ends_at,date_only)
                        VALUES (:title,:description,:location,:speaker,:starts_at,:ends_at,:date_only) RETURNING *
                    """
                else:
                    values["id"] = previous["id"]
                    statement = """
                        UPDATE program_items SET description=:description, location=:location, speaker=:speaker,
                            starts_at=:starts_at, ends_at=:ends_at, date_only=:date_only
                        WHERE id=:id RETURNING *
                    """
                row = (await db.execute(text(statement), values)).mappings().one()
                result = ProgramRecord.model_validate(row)
                await db.execute(
                    text("""
                    INSERT INTO audit_log(action,object_type,object_id,old_values,new_values)
                    VALUES (:action,'program_item',:id,CAST(:previous AS jsonb),CAST(:result AS jsonb))
                    """),
                    {
                        "action": "program_item_created" if previous is None else "program_item_updated",
                        "id": result.id,
                        "previous": ProgramRecord.model_validate(previous).model_dump_json()
                        if previous
                        else None,
                        "result": result.model_dump_json(),
                    },
                )

            await db.execute(
                text("""
                INSERT INTO audit_log(action,object_type,object_id,new_values)
                VALUES ('forum_program_loaded','event',1,jsonb_build_object('items',CAST(:count AS integer)))
                """),
                {"count": len(entries)},
            )
            return len(entries)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    print(f"Forum program items loaded: {asyncio.run(load_program())}")
