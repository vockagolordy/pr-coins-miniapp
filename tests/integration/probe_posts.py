"""Exercise publication moderation on a fresh event fixture."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from apps.api.posts import accepts_at
from apps.bot.notices import deliver_one
from packages.db.connection import create_engine
from tests.integration.probe_auth import ORIGIN, TOKEN, Client
from tests.integration.probe_awards import write
from tests.integration.probe_server import serve


async def prepare():
    engine = create_engine()
    try:
        async with engine.begin() as db:
            windows = (
                await db.execute(
                    text(
                        "SELECT starts_at,ends_at,clip_ends_at,story_ends_at FROM post_windows ORDER BY starts_at"
                    )
                )
            ).all()
            assert len(windows) == 3
            _, last_end, last_clip_end, last_story_end = windows[-1]
            assert last_clip_end == last_story_end == last_end - timedelta(hours=1)
            instant = timedelta(microseconds=1)
            for start, end, clip_end, story_end in windows:
                for kind, deadline in (("clip", clip_end or end), ("story", story_end or end)):
                    assert not await accepts_at(db, start - instant, kind)
                    assert await accepts_at(db, start, kind)
                    assert await accepts_at(db, deadline - instant, kind)
                    assert not await accepts_at(db, deadline, kind)
            await db.execute(text("DELETE FROM post_windows"))
            await db.execute(
                text("""
                INSERT INTO post_windows(starts_at,ends_at) VALUES(now()-interval '1 hour',now()+interval '1 hour')
            """)
            )
    finally:
        await engine.dispose()


async def change_window(*, reopen=False):
    engine = create_engine()
    try:
        async with engine.begin() as db:
            await db.execute(text("DELETE FROM post_windows"))
            if reopen:
                await db.execute(
                    text("""
                    INSERT INTO post_windows(starts_at,ends_at)
                    VALUES(now()-interval '1 hour',now()+interval '1 hour')
                """)
                )
    finally:
        await engine.dispose()


async def notices():
    with patch.dict(os.environ, DATABASE_URL=os.environ["POSTS_BOT_DATABASE_URL"]):
        engine = create_engine()
    bot = AsyncMock()
    try:
        async with engine.connect() as db:
            count = await db.scalar(text("SELECT count(*) FROM post_notices"))
        assert count == 13, count
        bot.send_message.side_effect = TimeoutError()
        assert await deliver_one(engine, bot)
        async with engine.begin() as db:
            assert (
                await db.scalar(
                    text("SELECT count(*) FROM post_notices WHERE attempts=1 AND finished_at IS NULL")
                )
                == 1
            )
            await db.execute(text("UPDATE post_notices SET next_attempt=now() WHERE attempts=1"))
        bot.send_message.side_effect = None
        for _ in range(count):
            assert await deliver_one(engine, bot)
        assert not await deliver_one(engine, bot)
        for query in (
            "SELECT token_hash FROM sessions",
            "UPDATE point_transactions SET amount=100",
            "UPDATE post_notices SET message='changed'",
            "INSERT INTO post_notices DEFAULT VALUES",
        ):
            async with engine.connect() as db:
                try:
                    await db.execute(text(query))
                except ProgrammingError as exc:
                    assert exc.orig.sqlstate == "42501"
                else:
                    raise AssertionError("Bot permissions exceeded queue delivery")
    finally:
        await engine.dispose()


def verify():
    asyncio.run(prepare())
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        admin, org, vol, user, other = [Client(server) for _ in range(5)]
        for client, uid in zip((admin, org, vol, user), range(990001, 990005)):
            client.login(uid)
        other.login(990005)
        other.call("/me/registration", data={"full_name": "Second Participant"})
        vol.call("/staff/posts", 403)
        user.call("/staff/posts", 403)

        def submit(client, kind, num, **extra):
            return write(
                client, "/me/posts", {"kind": kind, "url": f"https://vk.com/{kind}-12_{num}", **extra}
            )

        def approve(client, post, status=200, key=None):
            return write(client, f"/staff/posts/{post['id']}/decision", {"decision": "approve"}, status, key)

        for url in (
            "https://example.org/clip-12_1",
            "https://vk.com/story-12_1",
            "https://vk.com/clip-12_1?z=clip-12_2",
        ):
            write(user, "/me/posts", {"kind": "clip", "url": url}, 422)
        write(user, "/me/posts", {"kind": "clip", "url": "https://example.org/wall-12_1"}, 422)
        write(user, "/me/posts", {"kind": "story", "url": "https://vk.com/wall-12_1"}, 422)
        stories = [submit(user, "story", n) for n in range(1, 7)]
        assert user.call("/me/balance")["balance"] == 0
        assert len(user.call("/me/history")) == 6 and len(admin.call("/staff/posts")) == 6
        for p in stories[:4]:
            assert approve(org, p)["status"] == "approved"
        with ThreadPoolExecutor() as pool:
            results = list(pool.map(approve, (admin, org), stories[4:]))
        assert sorted(p["status"] for p in results) == ["approved", "rejected"]
        first = submit(user, "clip", 1)
        assert submit(user, "clip", 1, url="https://m.vk.com/clips-12?z=clip-12_1%2Fpl_1") == first
        alias = submit(other, "clip", 1, url="https://m.vk.com/clips-12?z=clip-12_1%2Fpl_1")
        with ThreadPoolExecutor() as pool:
            results = list(pool.map(approve, (admin, org), (first, alias)))
        assert sorted(p["status"] for p in results) == ["approved", "duplicate"]
        clip = submit(user, "clip", 2)
        with ThreadPoolExecutor() as pool:
            results = list(pool.map(lambda c: approve(c, clip, (200, 409)), (org, admin)))
        assert sum("detail" in result for result in results) == 1
        assert next(r for r in results if "detail" in r)["detail"]["post"]["status"] == "approved"
        clip = submit(user, "clip", 3)
        key = uuid4().hex
        assert approve(admin, clip, key=key) == approve(admin, clip, key=key)
        entry = next(h for h in user.call("/me/history") if h["post_request_id"] == clip["id"])
        write(org, f"/staff/transactions/{entry['id']}/cancel", {"reason": "Correction"}, 200)
        approve(admin, clip, 409)
        corrected = submit(user, "clip", 3, previous_id=clip["id"])
        reject = f"/staff/posts/{corrected['id']}/decision"
        write(admin, reject, {"decision": "reject"}, 422)
        assert (
            write(admin, reject, {"decision": "reject", "reason": "Missing tag"}, 200)["status"] == "rejected"
        )
        final = submit(user, "clip", 3, previous_id=corrected["id"])
        asyncio.run(change_window())
        write(user, "/me/posts", {"kind": "clip", "url": final["url"], "previous_id": corrected["id"]}, 409)
        assert approve(org, final)["status"] == "approved"
        history = user.call("/me/history")
        assert len(history) == 11
        assert history == user.call("/me/history?limit=3") + user.call(
            f"/me/history?before_id={history[2]['id']}"
        )
        assert (
            sum(h["amount"] for h in history if h["status"] == "completed")
            == user.call("/me/balance")["balance"]
        )
        assert next(h for h in history if h["id"] == entry["id"])["cancel_reason"] == "Correction"
        assert not org.call("/staff/posts")
        asyncio.run(notices())
        asyncio.run(change_window(reopen=True))
        for n in range(101, 110):
            submit(other, "clip", n)
        second = Client(server)
        second.login(990005)
        with ThreadPoolExecutor() as pool:
            results = list(
                pool.map(
                    lambda item: write(
                        item[0],
                        "/me/posts",
                        {"kind": "clip", "url": f"https://vk.com/clip-12_{item[1]}"},
                        (201, 409),
                    ),
                    ((other, 110), (second, 111)),
                )
            )
        assert sum("id" in result for result in results) == 1
        assert next(r["detail"]["code"] for r in results if "detail" in r) == "pending_limit"
        posts = [item for item in admin.call("/staff/posts") if item["user_id"] == other.call("/me")["id"]]
        assert len(posts) == 10
        for item in posts:
            write(
                admin,
                f"/staff/posts/{item['id']}/decision",
                {"decision": "reject", "reason": "Quota test"},
                200,
            )
        for n in range(120, 129):
            submit(other, "clip", n)
        assert (
            write(other, "/me/posts", {"kind": "clip", "url": "https://vk.com/clip-12_130"}, 429)["detail"][
                "code"
            ]
            == "submission_rate"
        )

        wall_url = "https://vk.com/wall-12_10"
        wall = submit(user, "clip", 10, url=wall_url)
        assert wall["publication_key"] == "wall-12_10" and wall["reward"] == 5
        variant = "https://m.vk.ru/club12?w=wall-12_10"
        assert submit(user, "clip", 10, url=variant) == wall
        another_user = Client(server)
        another_user.login(990006)
        another_user.call("/me/registration", data={"full_name": "Третий участник"})
        duplicate = submit(another_user, "clip", 10, url=variant)
        assert {wall["id"], duplicate["id"]} <= {p["id"] for p in org.call("/staff/posts")}
        with ThreadPoolExecutor() as pool:
            outcomes = list(pool.map(approve, (admin, org), (wall, duplicate)))
        assert sorted(p["status"] for p in outcomes) == ["approved", "duplicate"]
        another_post = submit(user, "clip", 11, url="https://vk.com/wall-12_11")
        rejected = write(
            org,
            f"/staff/posts/{another_post['id']}/decision",
            {"decision": "reject", "reason": "Нет отметки форума"},
            200,
        )
        assert rejected["status"] == "rejected"
        clip_in_wall = submit(another_user, "clip", 1, url=wall_url + "?z=clip-12_1")
        assert clip_in_wall["publication_key"] == "clip-12_1"
        assert approve(admin, clip_in_wall)["status"] == "duplicate"
    print("Publication formats, windows, moderation, ledger history and bot notification retries verified.")


if __name__ == "__main__":
    verify()
