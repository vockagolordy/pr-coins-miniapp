"""Run on a disposable stage 5 database with event_fixture.sql and the runtime login."""

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from sqlalchemy import text

from packages.db.connection import create_engine
from tests.integration.probe_server import serve

ORIGIN = "http://127.0.0.1:5173"
TOKEN = secrets.token_hex(32)


def launch_data(uid, age=0, *, username=None):
    user = {"id": uid, "first_name": "Demo"}
    if username is not None:
        user["username"] = username
    fields = {
        "query_id": secrets.token_hex(16),
        "user": json.dumps(user),
        "signature": "test",
        "auth_date": str(int(time.time()) - age),
    }
    secret = hmac.new(b"WebAppData", TOKEN.encode(), "sha256").digest()
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    fields["hash"] = hmac.new(secret, check.encode(), "sha256").hexdigest()
    return urlencode(fields)


class Client:
    def __init__(self, server):
        self.server = server
        self.jar = CookieJar()
        self.browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(self.jar))
        self.csrf = ""

    def call(self, path, status=200, data=None, *, method=None, **headers):
        request = Request(
            self.server + "/api/v1" + path,
            method=method,
            data=None if data is None else json.dumps(data).encode(),
            headers={
                "Content-Type": "application/json",
                "Origin": ORIGIN,
                "X-CSRF-Token": self.csrf,
                **headers,
            },
        )
        try:
            response = self.browser.open(request, timeout=10)
        except HTTPError as exc:
            response = exc
        with response:
            body = json.load(response)
            expected = status if isinstance(status, tuple) else (status,)
            assert response.status in expected, (path, response.status, body)
            if csrf := response.headers.get("X-CSRF-Token"):
                self.csrf = csrf
            return body

    def login(self, uid, *, username=None):
        return self.call("/auth/telegram", data={"initData": launch_data(uid, username=username)})


async def check_storage(profile_id, raw_cookie):
    engine = create_engine()
    try:
        async with engine.begin() as db:
            for action in ("role_assigned", "registered"):
                count = await db.scalar(
                    text("""
                    SELECT count(*) FROM audit_log a JOIN user_logs u ON u.id=a.user_log_id
                    WHERE u.user_id=:uid AND u.event=:action AND a.action=:action
                """),
                    {"uid": profile_id, "action": action},
                )
                assert count == 1
            updated = await db.execute(
                text("""
                UPDATE sessions SET expires_at=now()-interval '1 second' WHERE token_hash=:hash
            """),
                {"hash": hashlib.sha256(raw_cookie.encode()).digest()},
            )
            assert updated.rowcount == 1
    finally:
        await engine.dispose()


def verify():
    uid = 2**40 + secrets.randbelow(2**35)
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        a, b = Client(server), Client(server)
        a.call("/me", 401)
        for invalid in (
            launch_data(uid, 3600),
            launch_data(uid, -100),
            launch_data(uid) + "&user=another",
            launch_data(uid).replace("Demo", "Other"),
        ):
            a.call("/auth/telegram", 401, {"initData": invalid})
        a.call("/auth/telegram", 403, {"initData": launch_data(uid)}, Origin="https://example.org")
        data = launch_data(uid)
        a.call("/auth/telegram", data={"initData": data})
        token = next(iter(a.jar)).value
        reordered = "&".join(reversed(data.split("&")))
        a.call("/auth/telegram", data={"initData": reordered})
        assert next(iter(a.jar)).value == token
        b.call("/auth/telegram", 401, {"initData": reordered})
        with ThreadPoolExecutor() as pool:
            same = launch_data(uid)
            results = list(
                pool.map(lambda c: c.call("/auth/telegram", (200, 401), {"initData": same}), (a, b))
            )
        assert sum("role" in result for result in results) == 1
        with ThreadPoolExecutor() as pool:
            profiles = list(pool.map(lambda c: c.login(uid), (a, b)))
        assert profiles[0] == profiles[1]
        profile = profiles[0]
        assert profile["role"] is None and profile["registered_at"] is None
        assert b.call("/me") == profile
        assert a.call("/me/balance", 403)["detail"]["code"] == "registration_required"
        name = {"full_name": "Иванов Иван Иванович"}
        a.call("/me/registration", 403, name, **{"X-CSRF-Token": ""})
        a.call("/me/registration", 403, name, Origin="https://example.org")
        a.call("/me/registration", 422, dict(name, role="admin"))
        a.call("/me/registration", 422, {"full_name": "   "})
        with ThreadPoolExecutor() as pool:
            registered = list(pool.map(lambda c: c.call("/me/registration", data=name), (a, b)))
        assert registered[0] == registered[1] and registered[0]["registered_at"].endswith("+03:00")
        assert a.login(uid) == registered[0]
        assert a.call("/me/balance") == {"balance": 0}
        a.call("/me/registration", 409, {"full_name": "Другое имя"})
        staff_url = f"/staff/participants/{profile['id']}"
        a.call(staff_url, 403)
        a.login(uid, username="PRKit_User")
        a.call("/auth/telegram", data={"initData": launch_data(uid, age=60, username="Old_Tag")})
        search = "/staff/participants?" + urlencode({"q": "@prkit_USER"})
        a.call(search, 403)
        for offset, role in enumerate(("admin", "organizer", "volunteer"), 1):
            staff = Client(server)
            assert staff.login(990000 + offset)["role"] == role
            staff.call("/me/balance", 403)
            result = staff.call(staff_url, 403 if role == "volunteer" else 200)
            if role != "volunteer":
                assert result == registered[0]
                (match,) = staff.call(search)
                assert match["id"] == profile["id"] and match["telegram_username"] == "PRKit_User"
                assert staff.call("/staff/participants?q=prkit_user") == [match]
                assert staff.call("/staff/participants?q=%40Old_Tag") == []
            else:
                staff.call(search, 403)
        a.login(uid)
        organizer = Client(server)
        organizer.login(990002)
        assert organizer.call(search) == []
        cookie = next(iter(b.jar)).value
        b.call("/auth/logout", data={})
        b.call("/me", 401, Cookie=f"prcoins_session={cookie}")
        asyncio.run(check_storage(profile["id"], next(iter(a.jar)).value))
        a.call("/me", 401)
    print("Telegram login, registration, role checks, audit records and session lifecycle verified.")


if __name__ == "__main__":
    verify()
