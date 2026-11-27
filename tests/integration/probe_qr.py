"""Exercise QR management and awards against the disposable event fixture."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text

from apps.api.qr import state
from packages.db.connection import create_engine
from tests.integration.probe_auth import ORIGIN, TOKEN, Client
from tests.integration.probe_server import serve


def write(user, path, payload=None, status=200, key=None, method="POST"):
    return user.call(path, status, payload or {}, method=method, **{"Idempotency-Key": key or uuid4().hex})


async def claim_across_deadline(user, uid, admin, manage, claim):
    db = create_engine()
    task = None
    try:
        async with db.begin() as conn:
            await conn.execute(text("SELECT id FROM users WHERE id=:id FOR UPDATE"), {"id": uid})
            window = await asyncio.to_thread(write, admin, manage + "/start", {"seconds": 3})
            task = asyncio.create_task(asyncio.to_thread(write, user, claim))
            until = datetime.fromisoformat(window["ends_at"]) - datetime.now(UTC)
            await asyncio.sleep(max(0, until.total_seconds()) + 0.15)
        result = await task
        assert result["outcome"] == "awarded"
        assert datetime.fromisoformat(result["transaction"]["created_at"]) >= datetime.fromisoformat(
            window["ends_at"]
        )
    finally:
        if task:
            await task
        await db.dispose()


def verify():
    now = datetime.now(UTC)
    row = {"status": "scheduled", "starts_at": now, "ends_at": now + timedelta(seconds=5)}
    assert state(row, now - timedelta(microseconds=1)) == "scheduled"
    assert state(row, now) == "open" and state(row, row["ends_at"]) == "expired"

    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        admin, org, vol, user = [Client(server) for _ in range(4)]
        for client, tid in zip((admin, org, vol, user), range(990001, 990005)):
            client.login(tid)
        key = uuid4().hex
        free = write(admin, "/staff/qr", status=201, key=key)
        assert free == write(admin, "/staff/qr", status=201, key=key)
        assert free["program_title"] is None
        visit = next(c for c in org.call("/staff/qr") if c["code"] == "demo-visit")
        assert visit["title"] == "Посещение" and visit["program_title"] == "Демо: PR-кампания"
        assert "program_title" not in user.call("/qr/demo-visit")
        code = free["code"]
        manage, claim = "/staff/qr/" + code, "/qr/" + code + "/claim"
        assert not any(c["code"] == code for c in vol.call("/staff/qr"))
        vol.call(manage + "/image", 404)
        assert write(user, claim, status=409)["detail"]["code"] == "free_qr"
        user.call("/qr/unknown-probe", 404)
        point = {"title": "Секция НПК", "description": "Тест", "reward": 11, "kind": "npk"}
        program_entry = org.call("/staff/program")[0]
        section = program_entry["id"]
        point["program_item_id"] = section
        assigned = write(org, manage + "/assign", {"new_activity": point})
        assert assigned["url"] == free["url"] and assigned["reward"] == 11
        assert assigned["program_title"] == program_entry["title"]
        write(admin, manage + "/assign", {"new_activity": point}, 409)
        write(admin, "/staff/qr/demo-spare/assign", {"activity_id": assigned["activity_id"]}, 409)
        assert code in [c["code"] for c in vol.call("/staff/qr")]
        with vol.browser.open(server + "/api/v1" + manage + "/image") as response:
            assert (
                response.headers.get_content_type() == "image/png"
                and response.read(8) == b"\x89PNG\r\n\x1a\n"
            )
        write(vol, manage + "/start", {"seconds": 60}, 403)
        write(vol, claim, status=403)
        user.call("/staff/qr", 403)
        schedule = {
            "starts_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "ends_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
        }
        with ThreadPoolExecutor() as pool:
            outcomes = list(
                pool.map(lambda c: write(c, manage + "/schedule", schedule, (200, 409)), (org, admin))
            )
        assert sum(r.get("status") == "scheduled" for r in outcomes) == 1
        write(org, manage + "/schedule", schedule, method="PATCH")
        assert write(user, claim, status=409)["detail"]["code"] == "window_scheduled"
        write(admin, manage + "/schedule/cancel")
        write(org, manage + "/schedule", schedule)
        write(admin, manage + "/start", {"seconds": 60})
        write(org, manage + "/schedule", schedule, 409, method="PATCH")
        write(org, manage + "/start", {"seconds": 10}, 409)
        claim_key = uuid4().hex
        with ThreadPoolExecutor() as pool:
            scans = list(pool.map(lambda _: write(user, claim, key=claim_key), range(2)))
        assert {r["outcome"] for r in scans} == {"already_awarded", "awarded"}
        tid = scans[0]["transaction"]["id"]
        assert all(r["transaction"]["id"] == tid and r["balance"] == 11 for r in scans)
        second = "/staff/qr/demo-visit"
        write(admin, second + "/start", {"seconds": 60})
        cooldown = write(user, "/qr/demo-visit/claim", status=429)
        assert 0 < cooldown["detail"]["retry_after"] <= 60
        write(org, manage + "/stop")
        assert write(user, claim)["outcome"] == "already_awarded"
        write(admin, f"/staff/transactions/{tid}/cancel", {"reason": "Проверка"})
        assert write(user, claim, key=claim_key)["outcome"] == "cancelled"
        fresh = Client(server)
        uid = fresh.login(10**12 + uuid4().int % 10**10)["id"]
        fresh.call("/me/registration", data={"full_name": "Тест QR"})
        assert write(fresh, claim, status=409)["detail"]["code"] == "window_closed"
        asyncio.run(claim_across_deadline(fresh, uid, admin, manage, claim))
        assert fresh.call("/qr/" + code)["status"] == "expired"
        contender = Client(server)
        recipient = contender.login(10**12 + uuid4().int % 10**10)["id"]
        contender.call("/me/registration", data={"full_name": "Тест повтора"})
        assert write(contender, claim, status=409)["detail"]["code"] == "window_expired"
        write(admin, manage + "/start", {"seconds": 60})
        with ThreadPoolExecutor() as pool:
            manual = pool.submit(
                write,
                admin,
                "/staff/transactions",
                {"user_id": recipient, "activity_id": assigned["activity_id"], "amount": 7, "reason": "Тест"},
                (201, 409),
            )
            scan = pool.submit(write, contender, claim)
            assert scan.result()["outcome"] in ("already_awarded", "awarded")
            manual.result()
        assert len(contender.call("/me/history")) == 1
        attendee = Client(server)
        member = attendee.login(10**12 + uuid4().int % 10**10)["id"]
        attendee.call("/me/registration", data={"full_name": "Тест секции"})
        sibling = write(org, "/staff/activities", dict(point, title="Выступающий"), 201)
        write(
            admin,
            "/staff/transactions",
            {"user_id": member, "activity_id": sibling["id"], "amount": 11, "reason": "Участие в секции"},
            201,
        )
        assert write(attendee, claim, status=409)["detail"]["code"] == "section_credited"
        another = write(org, "/staff/qr", status=201)["code"]
        standalone = write(
            org, "/staff/qr/" + another + "/assign", {"new_activity": dict(point, program_item_id=None)}
        )
        assert standalone["program_title"] is None
        write(org, "/staff/qr/" + another + "/start", {"seconds": 60})
        assert write(attendee, "/qr/" + another + "/claim")["outcome"] == "awarded"
        question = next(p for p in org.call("/staff/activities") if p["kind"] == "question")
        manage_question = "/staff/qr/demo-spare"
        assigned_question = write(org, manage_question + "/assign", {"activity_id": question["id"]})
        assert assigned_question["title"] == "Вопрос"
        assert assigned_question["program_title"] == visit["program_title"]
        write(org, manage_question + "/start", {"seconds": 180})
        for source in ("qr", "manual"):
            speaker = Client(server)
            speaker_id = speaker.login(10**12 + uuid4().int % 10**10)["id"]
            speaker.call("/me/registration", data={"full_name": "Тест вопроса"})
            if source == "qr":
                award = write(speaker, "/qr/demo-spare/claim")
                assert write(speaker, "/qr/demo-spare/claim")["outcome"] == "already_awarded"
            else:
                award = write(
                    org,
                    "/staff/transactions",
                    {"user_id": speaker_id, "activity_id": question["id"], "amount": 5, "reason": "Вопрос"},
                    201,
                )
            assert award["balance"] == 15
            assert write(speaker, "/qr/demo-visit/claim")["outcome"] == "already_awarded"
            assert {row["source"] for row in speaker.call("/me/history")} == {source, "attendance"}
        visitor = Client(server)
        visitor_id = visitor.login(10**12 + uuid4().int % 10**10)["id"]
        visitor.call("/me/registration", data={"full_name": "Тест посещения"})
        assert write(visitor, "/qr/demo-visit/claim")["balance"] == 10
        assert write(visitor, "/qr/demo-spare/claim", status=429)["detail"]["code"] == "qr_cooldown"
        result = write(
            org,
            "/staff/transactions",
            {
                "user_id": visitor_id,
                "activity_id": question["id"],
                "amount": 5,
                "reason": "Вопрос после посещения",
            },
            201,
        )
        assert result["balance"] == 15 and len(visitor.call("/me/history")) == 2
        pending = Client(server)
        pending.login(990005)
        write(pending, claim, status=403)
    print(
        "QR pool, permanent assignment, PNG access, window lifecycle, receipt time and concurrent awards verified."
    )


if __name__ == "__main__":
    verify()
