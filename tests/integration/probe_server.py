"""Verify stage 4.1 against a running test PostgreSQL via DATABASE_URL."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from http.cookiejar import CookieJar
from unittest.mock import AsyncMock, patch
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from aiogram import Bot
from aiogram.methods import SendMessage
from aiogram.types import Update

from apps.bot.main import create_dispatcher


@contextmanager
def serve(environment, enabled):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "apps.api.main:app",
        "--port",
        str(port),
        "--no-access-log",
        "--no-proxy-headers",
    ]
    env = dict(os.environ, APP_ENV=environment, ENABLE_LOCAL_SESSIONS=enabled)
    proc = subprocess.Popen(command, env=env)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("API exited during startup")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise TimeoutError("API startup timed out")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def verify_api():
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def request(path, role=None, headers=None):
        body = None if role is None else json.dumps({"role": role}).encode()
        req = Request(
            url + path,
            data=body,
            headers={"Content-Type": "application/json", "X-Local-Demo": "1", **(headers or {})},
        )
        try:
            response = client.open(req, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            assert response.headers["X-Request-ID"]
            return response.status, json.load(response)

    session = "/api/v1/local/session"
    me = "/api/v1/local/me"
    with serve("local-test", "1") as url:
        assert request("/health/ready") == (200, {"status": "ready"})
        assert request(me)[0] == 401
        for role in ("participant", "volunteer", "organizer", "admin"):
            assert request(session, role) == (200, {"role": role})
            assert request(me) == (200, {"role": role})
        assert request(session, "other")[0] == 422
        assert request(session, "admin", {"X-Local-Demo": ""})[0] == 403
        assert request(session, "admin", {"Origin": "https://example.org"})[0] == 403
        assert request(me, headers={"Host": "example.org"})[0] == 403
    with serve("local-test", "1") as url:
        assert request(me)[0] == 401
        assert request("/health/ready")[0] == 200
    with serve("production", "0") as url:
        assert request(session, "admin")[0] == 404
        assert request(me)[0] == 404
    env = dict(os.environ, APP_ENV="production", ENABLE_LOCAL_SESSIONS="1")
    invalid = subprocess.run(
        [sys.executable, "-c", "import apps.api.main"], env=env, capture_output=True, text=True, check=False
    )
    assert invalid.returncode and "Local sessions require" in invalid.stderr


async def verify_bot():
    url = "https://example.org/miniapp"
    dispatcher = create_dispatcher(url)
    async with Bot("123456:local_test") as bot:
        for chat_type in ("private", "group"):
            update = Update.model_validate(
                {
                    "update_id": 1,
                    "message": {
                        "message_id": 1,
                        "date": 1,
                        "chat": {"id": 1, "type": chat_type},
                        "text": "/start",
                        "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
                    },
                }
            )
            with patch.object(Bot, "__call__", new_callable=AsyncMock) as send:
                await dispatcher.feed_update(bot, update)
                if chat_type == "group":
                    send.assert_not_awaited()
                    continue
                method = send.await_args.args[0]
                assert isinstance(method, SendMessage)
                assert method.reply_markup.inline_keyboard[0][0].web_app.url == url


if __name__ == "__main__":
    verify_api()
    asyncio.run(verify_bot())
    print("Local sessions, API restart, production isolation and bot /start verified.")
