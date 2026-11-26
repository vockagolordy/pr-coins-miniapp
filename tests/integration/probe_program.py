"""Exercise stage 7.1 on an isolated database with the stage 5 fixture."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text

from packages.db.connection import create_engine
from tests.integration.probe_auth import ORIGIN, TOKEN, Client
from tests.integration.probe_server import serve


async def check_audit(entry_id):
    engine = create_engine()
    try:
        async with engine.connect() as db:
            rows = (
                (
                    await db.execute(
                        text("""
                SELECT action,old_values,new_values FROM audit_log
                WHERE object_type='program_item' AND object_id=:id ORDER BY id
            """),
                        {"id": entry_id},
                    )
                )
                .mappings()
                .all()
            )
            assert [r["action"] for r in rows] == ["program_item_created", "program_item_updated"]
            assert rows[0]["new_values"] == rows[1]["old_values"]
            assert rows[1]["new_values"]["location"] == "Зал Б"
    finally:
        await engine.dispose()


def verify():
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        admin, organizer, volunteer, attendee = (Client(server) for _ in range(4))
        for user, uid in zip((admin, organizer, volunteer, attendee), range(990001, 990005)):
            user.login(uid)

        def write(user, path, payload, status=201, method="POST", key=None):
            return user.call(path, status, payload, method=method, **{"Idempotency-Key": key or uuid4().hex})

        schedule, points = "/staff/program", "/staff/activities"
        talk = {
            "title": "Медиа форума",
            "description": "Обсуждение кейса",
            "location": "Зал А",
            "speaker": "Анна",
            "starts_at": "2026-11-28T09:00:00Z",
            "ends_at": "2026-11-28T10:00:00Z",
        }
        key = uuid4().hex
        with ThreadPoolExecutor() as pool:
            results = list(pool.map(lambda _: write(organizer, schedule, talk, key=key), range(2)))
        assert results[0] == results[1]
        entry_id = results[0]["id"]
        assert results[0]["starts_at"].endswith("+03:00")
        write(organizer, schedule, dict(talk, title="Другая тема"), 409, key=key)
        write(admin, f"{schedule}/{entry_id}", {"location": "Зал Б"}, 200, "PATCH")
        write(admin, f"{schedule}/{entry_id}", {"ends_at": talk["starts_at"]}, 422, "PATCH")
        break_id = write(admin, schedule, dict(talk, title="Перерыв", speaker=None))["id"]
        excursion = {
            "title": "Экскурсии",
            "location": "Место уточняется",
            "starts_at": "2026-11-30T00:00:00+03:00",
            "date_only": True,
        }
        write(admin, schedule, dict(excursion, starts_at="2026-11-30T11:00:00+03:00"), 422)
        trip = write(admin, schedule, excursion)
        assert trip["date_only"] and trip["ends_at"] is None
        timing = {"date_only": False, "starts_at": "2026-11-30T11:00:00+03:00"}
        timed_trip = write(admin, f"{schedule}/{trip['id']}", timing, 200, "PATCH")
        assert timed_trip["starts_at"] == timing["starts_at"] and timed_trip["ends_at"] is None
        base = {"title": "Посещение", "kind": "visit", "description": "Отметка в зале", "reward": 10}
        visit = write(admin, points, dict(base, program_item_id=entry_id))
        question = write(
            organizer, points, dict(base, kind="question", title="Вопрос", reward=5, program_item_id=entry_id)
        )
        standalone = write(organizer, points, base)
        write(organizer, f"{points}/{visit['id']}", {"title": "Посещение зала"}, 200, "PATCH")
        write(admin, f"{points}/{visit['id']}", {"reward": 11}, 422, "PATCH")
        for invalid in (0, -1, 1.5, True):
            write(admin, points, dict(base, reward=invalid), 422)
        write(admin, points, dict(base, program_item_id=2**60), 404)
        write(admin, schedule, dict(talk, location=" "), 422)
        write(admin, schedule, dict(talk, starts_at="2026-11-28T12:00:00"), 422)
        for user in (volunteer, attendee):
            write(user, schedule, talk, 403)
            write(user, points, base, 403)
            user.call(points, 403)
        Client(server).call("/program", 401)
        volunteer.call("/program", 403)
        entries = {r["id"]: r for r in attendee.call("/program")}
        assert entries[break_id]["activities"] == []
        assert entries[entry_id]["location"] == "Зал Б"
        linked = entries[entry_id]["activities"]
        assert [(a["id"], a["reward"]) for a in linked] == [(visit["id"], 10), (question["id"], 5)]
        assert linked[0]["title"] == "Посещение зала"
        assert standalone["id"] in [p["id"] for p in organizer.call(points)]
        assert all(a["id"] != standalone["id"] for r in entries.values() for a in r["activities"])
        assert admin.call(schedule) == organizer.call("/program") == list(entries.values())
        asyncio.run(check_audit(entry_id))
    print("Program permissions, schedule, point rewards, concurrent retries and audit verified.")


if __name__ == "__main__":
    verify()
