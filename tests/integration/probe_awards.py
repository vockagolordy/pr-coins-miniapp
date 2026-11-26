"""Run against the disposable stage 5 fixture with a restricted runtime login."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text

from packages.db.connection import create_engine
from tests.integration.probe_auth import ORIGIN, TOKEN, Client
from tests.integration.probe_server import serve

PATH = "/staff/transactions"


def write(user, path, payload, status=201, key=None):
    return user.call(path, status, payload, **{"Idempotency-Key": key or uuid4().hex})


async def check_db(uid, failed_key):
    engine = create_engine()
    try:
        async with engine.connect() as db:
            params = {"uid": uid}
            for table, clause in [
                ("point_transactions", "user_id=:uid"),
                ("user_logs", "user_id=:uid AND event IN ('manual_award','cancel_award')"),
                (
                    "audit_log",
                    "object_id=:uid AND action IN ('manual_award','cancel_award') AND user_log_id IS NOT NULL",
                ),
            ]:
                count = await db.scalar(text(f"SELECT count(*) FROM {table} WHERE {clause}"), params)
                assert count == (4 if table == "point_transactions" else 5), (table, count)
            assert (
                await db.scalar(
                    text("SELECT count(*) FROM idempotency_keys WHERE key=:key"), {"key": failed_key}
                )
                == 0
            )
    finally:
        await engine.dispose()


def verify():
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        admin, org, volunteer, user, other = [Client(server) for _ in range(5)]
        for i, client in enumerate((admin, org, volunteer), 990001):
            client.login(i)
        uid = user.login(10**12 + uuid4().int % 10**10)["id"]
        user.call("/me/registration", data={"full_name": "Тестовый участник"})
        incomplete = other.login(990005)["id"]
        point = org.call("/staff/activities")[0]
        payload = {"user_id": uid, "activity_id": point["id"], "reason": "Помощь спикеру", "amount": 17}
        key = uuid4().hex
        for value in (0, -1, 0.5, True, "2"):
            write(admin, PATH, dict(payload, amount=value), 422)
        write(admin, PATH, dict(payload, reason="  "), 422)
        write(admin, PATH, dict(payload, user_id=incomplete), 409)
        write(admin, PATH, dict(payload, user_id=admin.call("/me")["id"]), 404)
        write(volunteer, PATH, payload, 403)
        write(user, PATH, payload, 403)
        other.call("/me/history", 403)
        with ThreadPoolExecutor() as pool:
            first, replay = list(pool.map(lambda _: write(org, PATH, payload, key=key), range(2)))
        assert first == replay and first["balance"] == 17
        write(org, PATH, dict(payload, amount=18), 409, key)
        write(admin, PATH, payload, 409)
        tid = first["transaction"]["id"]
        cancel_path = f"{PATH}/{tid}/cancel"
        reason = {"reason": "Исправление"}
        cancel_key = uuid4().hex
        assert write(admin, cancel_path, reason, 200, cancel_key)["balance"] == 0
        assert write(admin, cancel_path, reason, 200, cancel_key)["transaction"]["amount"] == 17
        write(admin, cancel_path, reason, 409)
        org.call(
            f"/staff/activities/{point['id']}",
            data={"title": "Обновлённый пункт"},
            method="PATCH",
            **{"Idempotency-Key": uuid4().hex},
        )

        def compete(client):
            result = write(client, PATH, payload, (201, 409))
            if "detail" in result:
                assert result["detail"]["code"] == "activity_credited"
                return None
            return result

        with ThreadPoolExecutor() as pool:
            winners = [v for v in pool.map(compete, (org, admin)) if v]
        assert len(winners) == 1
        assert write(org, PATH, payload, key=key) == first
        for _ in range(2):
            write(admin, PATH, {**payload, "activity_id": None, "amount": 1})
        assert user.call("/me/balance") == {"balance": 19}
        hist = user.call("/me/history")
        assert len(hist) == 4 and hist[-1]["activity_name_snapshot"] == point["title"]
        assert hist[-1]["status"] == "cancelled" and hist[-1]["cancel_reason"] == reason["reason"]
        assert hist[-2]["activity_name_snapshot"] == "Обновлённый пункт"
        assert hist == user.call("/me/history?limit=2") + user.call(f"/me/history?before_id={hist[1]['id']}")
        assert "author_id" not in hist[0] and hist[0]["created_at"].endswith("+03:00")
        staff_path = f"/staff/participants/{uid}/history"
        assert len(org.call(staff_path)) == 4
        volunteer.call(staff_path, 403)
        user.call(staff_path, 403)
        assert (
            next(a for a in org.call("/staff/activities") if a["id"] == point["id"])["reward"]
            == point["reward"]
        )

        failed_key = uuid4().hex
        if restricted := os.getenv("AWARDS_NO_AUDIT_DATABASE_URL"):
            with patch.dict(os.environ, DATABASE_URL=restricted), serve("local-test", "0") as isolated:
                limited = Client(isolated)
                limited.login(990001)
                write(limited, PATH, {**payload, "activity_id": None}, 503, failed_key)
                write(limited, f"{PATH}/{hist[0]['id']}/cancel", reason, 503)
            assert user.call("/me/history") == hist and user.call("/me/balance") == {"balance": 19}
        asyncio.run(check_db(uid, failed_key))
    print("Manual awards, cancellation, concurrent retries, snapshots and journals verified.")


if __name__ == "__main__":
    verify()
