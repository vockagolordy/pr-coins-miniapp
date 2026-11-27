"""Run on a fresh event fixture with a restricted PostgreSQL login."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from packages.db.connection import create_engine
from tests.integration.probe_auth import ORIGIN, TOKEN, Client
from tests.integration.probe_awards import write
from tests.integration.probe_server import serve


async def seed():
    engine = create_engine()
    try:
        async with engine.begin() as db:
            for i, amount in enumerate([100, 100, 90, 80, 70, 60, 50, 40, 30, 20, 20, 0]):
                uid = await db.scalar(
                    text("""
                    INSERT INTO users(telegram_id,role,full_name,registered_at)
                    VALUES (:tg,'participant',:name,now()) RETURNING id
                """),
                    {"tg": 999000 + i, "name": f"Иванов Алексей {i}"},
                )
                if amount:
                    await db.execute(
                        text("""
                        INSERT INTO point_transactions(user_id,amount,source,author_id,reason)
                        SELECT :uid,:amount,'manual',id,'Seed' FROM users WHERE telegram_id=990001
                    """),
                        {"uid": uid, "amount": amount},
                    )
            await db.execute(text("DELETE FROM post_windows"))
            await db.execute(
                text(
                    "INSERT INTO post_windows(starts_at,ends_at) VALUES(now()-interval '1 day',now()+interval '1 day')"
                )
            )
    finally:
        await engine.dispose()


async def check_block(uid):
    engine = create_engine()
    try:
        async with engine.connect() as db:
            assert not await db.scalar(
                text("SELECT count(*) FROM contest_participants WHERE id=:uid"), {"uid": uid}
            )
            assert (
                await db.scalar(
                    text("""
                SELECT count(*) FROM audit_log a JOIN user_logs l ON l.id=a.user_log_id
                WHERE l.user_id=:uid AND a.actor_id=l.actor_id AND a.action=l.event
                AND a.action='participant_blocked' AND l.reason=a.reason AND a.reason='Review'
                AND a.old_values='{"blocked": false}' AND a.new_values='{"blocked": true}'
            """),
                    {"uid": uid},
                )
                == 1
            )
        try:
            async with engine.begin() as db:
                await db.execute(
                    text("""
                    INSERT INTO post_requests(user_id,kind,reward,url,publication_key)
                    VALUES(:uid,'clip',5,'blocked','blocked')
                """),
                    {"uid": uid},
                )
        except IntegrityError:
            pass
        else:
            raise AssertionError("Database accepted a blocked recipient")
    finally:
        await engine.dispose()


def verify():
    asyncio.run(seed())
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        admin, org, vol, user, incomplete = [Client(server) for _ in range(5)]
        for i, c in enumerate((admin, org, vol, user, incomplete), 990001):
            c.login(i)
        uid = user.call("/me")["id"]
        top = user.call("/me/ranking")
        assert len(top["top"]) == 11 and [r["place"] for r in top["top"]][:3] == [1, 1, 3]
        assert {r["place"] for r in top["top"][-2:]} == {10}
        assert top["own"] == {"place": 12, "balance": 0}
        assert all(set(r) == {"name", "place", "balance"} and r["name"] == "Алексей И." for r in top["top"])
        full = admin.call("/staff/ranking")
        assert len(full) == 13 and [r["place"] for r in full[-2:]] == [12, 12]
        assert full == org.call("/staff/ranking?limit=3") + org.call("/staff/ranking?offset=3")
        incomplete.call("/me/ranking", 403)
        for client in (vol, org, admin):
            client.call("/me/ranking", 403)
        block = f"/staff/participants/{uid}/block"
        payload = {"blocked": True, "reason": "Review"}
        for client in (vol, user):
            for path in (
                "/staff/ranking",
                "/staff/statistics/activities",
                "/staff/participants?q=1",
                "/staff/transactions",
            ):
                client.call(path, 403)
            write(client, block, payload, 403)
        write(org, block, payload, 403)
        assert len(org.call("/staff/participants?q=%D0%B8%D0%B2%D0%B0%D0%BD%D0%BE%D0%B2")) == 12
        assert admin.call("/staff/participants?q=990005") == []
        pid = next(p["id"] for p in org.call("/staff/activities") if p["kind"] == "question")

        def count():
            return next(p["participants"] for p in org.call("/staff/statistics/activities") if p["id"] == pid)

        award = {"user_id": uid, "amount": 7, "reason": "Test"}
        post = {"kind": "clip", "url": "https://vk.com/clip-123_1"}
        pending = write(user, "/me/posts", post)
        reset = write(admin, f"/staff/participants/{uid}/reset-role", {"reason": "Review"}, 409)
        assert reset["detail"]["code"] == "participant_has_history"
        assert count() == 0
        write(admin, "/staff/transactions", award)
        assert count() == 0
        tid = write(org, "/staff/transactions", dict(award, activity_id=pid))["transaction"]["id"]
        assert count() == 1
        write(admin, f"/staff/transactions/{tid}/cancel", {"reason": "Correction"}, 200)
        assert count() == 0
        write(org, "/staff/transactions", dict(award, activity_id=pid))
        assert count() == 1
        feed = org.call("/staff/transactions")
        assert feed == admin.call("/staff/transactions?limit=2") + admin.call(
            f"/staff/transactions?before_id={feed[1]['id']}"
        )
        assert next(r for r in feed if r["id"] == tid)["status"] == "cancelled"
        write(admin, block, dict(payload, reason=" "), 422)
        second_admin_session = Client(server)
        second_admin_session.login(990001)
        with ThreadPoolExecutor() as pool:
            results = list(
                pool.map(lambda c: write(c, block, payload, (200, 409)), (admin, second_admin_session))
            )
        assert len([r for r in results if r.get("blocked")]) == 1
        asyncio.run(check_block(uid))
        assert user.call("/me/ranking")["own"] is None
        assert uid not in [r["id"] for r in org.call("/staff/ranking")]
        assert admin.call("/staff/participants?q=990004")[0]["blocked"]
        assert user.call("/me/balance")["balance"] == 24
        tour = next(p for p in org.call("/staff/activities") if p["kind"] == "tour")
        write(org, "/staff/qr/demo-spare/assign", {"activity_id": tour["id"]}, 200)
        review = f"/staff/posts/{pending['id']}/decision"
        for c, path, body in [
            (user, "/me/posts", post),
            (admin, "/staff/transactions", award),
            (org, review, {"decision": "approve"}),
            (user, "/qr/demo-spare/claim", {}),
        ]:
            assert write(c, path, body, 409)["detail"]["code"] == "participant_blocked"
        unblocked = dict(payload, blocked=False)
        for client in (org, vol, user):
            write(client, block, unblocked, 403)
        key = uuid4().hex
        assert write(admin, block, unblocked, 200, key) == write(admin, block, unblocked, 200, key)
        assert user.call("/me/ranking")["own"] == {"place": 10, "balance": 24}
        assert write(admin, review, {"decision": "approve"}, 200)["status"] == "approved"
        assert org.call("/staff/transactions?limit=1")[0]["publication_url"] == post["url"]
        assert user.call("/me/balance")["balance"] == 29
    print(
        "Verified ranking ties, privacy, search, statistics, operation feed, concurrent blocks and award restrictions."
    )


if __name__ == "__main__":
    verify()
