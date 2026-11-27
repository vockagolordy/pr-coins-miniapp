import asyncio
import json
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter
from sqlalchemy import text

from apps.api.program import PointFields, ProgramFields, ProgramRecord
from packages.db.connection import create_engine


class SeedEntry(ProgramFields):
    rewards: tuple[Literal["visit", "question", "npk"], ...] = ()


async def load_rewards(db, entries, rates):
    loaded = await db.scalar(
        text("""
        SELECT EXISTS (
            SELECT FROM audit_log
            WHERE action='forum_rewards_loaded' AND object_type='event' AND object_id=1
        )
        """)
    )
    if loaded:
        return 0

    added = 0
    for entry in entries:
        note = entry.description if entry.date_only else ""
        if not entry.rewards and not note:
            continue
        item_id = await db.scalar(
            text("""
            SELECT p.id FROM audit_log a JOIN program_items p ON p.id=a.object_id
            WHERE a.object_type='program_item' AND a.actor_id IS NULL
                AND a.action IN ('program_item_created','program_item_updated')
                AND a.new_values->>'title'=:title AND a.new_values->>'starts_at'=:starts_at
            ORDER BY a.id DESC LIMIT 1
            """),
            {"title": entry.title, "starts_at": entry.moscow_time(entry.starts_at)},
        )
        if item_id is None:
            raise ValueError(f"Program import record missing for {entry.title}")

        if note:
            await db.execute(
                text("""
                WITH changed AS (
                    UPDATE program_items SET description=:note WHERE id=:id AND description=''
                    RETURNING id, description
                )
                INSERT INTO audit_log(action,object_type,object_id,old_values,new_values)
                SELECT 'program_item_updated','program_item',id,jsonb_build_object('description',''),
                    jsonb_build_object('description',description) FROM changed
                """),
                {"id": item_id, "note": note},
            )

        for kind in entry.rewards:
            point = PointFields(kind=kind, program_item_id=item_id, description=entry.title, **rates[kind])
            created = await db.scalar(
                text("""
                WITH added AS (
                    INSERT INTO activities(program_item_id,kind,title,description,reward)
                    SELECT :program_item_id,:kind,:title,:description,:reward
                    WHERE NOT EXISTS (
                        SELECT FROM activities WHERE program_item_id=:program_item_id AND kind=:kind
                    )
                    RETURNING *
                )
                INSERT INTO audit_log(action,object_type,object_id,new_values)
                SELECT 'activity_created','activity',id,to_jsonb(added) FROM added RETURNING object_id
                """),
                point.model_dump(),
            )
            added += int(created is not None)

    await db.execute(
        text("""
        INSERT INTO audit_log(action,object_type,object_id,new_values)
        VALUES ('forum_rewards_loaded','event',1,jsonb_build_object('items',CAST(:count AS integer)))
        """),
        {"count": added},
    )
    return added


async def load_program():
    source = Path(__file__).with_suffix(".json")
    entries = TypeAdapter(list[SeedEntry]).validate_json(source.read_bytes())
    rates = json.loads(source.with_name("forum_rewards.json").read_bytes())
    engine = create_engine()
    try:
        async with engine.begin() as db:
            await db.execute(text("LOCK TABLE program_items, activities IN SHARE ROW EXCLUSIVE MODE"))
            loaded = await db.scalar(
                text("""
                SELECT EXISTS (
                    SELECT FROM audit_log
                    WHERE action='forum_program_loaded' AND object_type='event' AND object_id=1
                )
                """)
            )
            if loaded:
                return 0, await load_rewards(db, entries, rates)

            for entry in entries:
                values = entry.model_dump(exclude={"rewards"})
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
            return len(entries), await load_rewards(db, entries, rates)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    program, rewards = asyncio.run(load_program())
    print(f"Forum program items loaded: {program}, reward points added: {rewards}")
