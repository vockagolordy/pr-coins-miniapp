"""Run the isolated Telegram phone review from scripts/telegram-review.ps1."""

import asyncio
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from urllib.parse import urlencode

import segno
import uvicorn
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from packages.db.connection import create_engine


async def review_data():
    engine = create_engine()
    try:
        async with engine.begin() as db:
            await db.execute(text("SELECT id FROM event_settings WHERE id=1 FOR UPDATE"))
            code = await db.scalar(text("SELECT code FROM qr_codes WHERE code='phone-review'"))
            if not code:
                await db.execute(
                    text("""
                    WITH owner AS (
                        INSERT INTO users(telegram_id,role) VALUES (9223372036854775807,'organizer') RETURNING id
                    ), point AS (
                        INSERT INTO activities(kind,title,description,reward)
                        VALUES ('visit','Проверка на телефоне','Демонстрационный пункт',5) RETURNING id
                    )
                    INSERT INTO qr_codes(code,activity_id,assigned_by,assigned_at,status,starts_at,ends_at)
                    SELECT 'phone-review',point.id,owner.id,now(),'open',now(),now()+interval '1 day'
                    FROM point,owner
                """)
                )
            else:
                await db.execute(
                    text("""
                    UPDATE qr_codes SET status='open',starts_at=now(),ends_at=now()+interval '1 day'
                    WHERE code='phone-review'
                """)
                )
            await db.execute(
                text("""
                INSERT INTO post_windows(starts_at,ends_at)
                SELECT now(), now()+interval '1 day'
                WHERE NOT EXISTS (SELECT FROM post_windows WHERE ends_at>now())
            """)
            )
    finally:
        await engine.dispose()


def cloudflared():
    found = shutil.which("cloudflared")
    if found:
        return found
    for root in ("ProgramFiles", "ProgramFiles(x86)"):
        path = Path(os.environ[root]) / "cloudflared" / "cloudflared.exe"
        if path.is_file():
            return str(path)
    raise RuntimeError("Install Cloudflare.cloudflared with winget and reopen PowerShell.")


async def serve():
    binary = cloudflared()
    name = os.environ["VITE_BOT_USERNAME"]
    token = os.environ.pop("PRCOINS_REVIEW_TOKEN")
    bot_db = os.environ.pop("PRCOINS_BOT_DATABASE_URL")
    async with Bot(token) as bot:
        identity = await bot.get_me()
        if identity.username.casefold() != name.casefold():
            raise RuntimeError("Token belongs to a different bot.")
        if (await bot.get_webhook_info()).url:
            raise RuntimeError("This bot already has a webhook. Use a dedicated test bot.")
    os.environ.update(APP_ENV="staging", ENABLE_LOCAL_SESSIONS="0", TELEGRAM_BOT_ID=str(identity.id))
    from apps.api.main import app

    app.mount("/", StaticFiles(directory="apps/web/dist-telegram", html=True))
    await review_data()
    with socket.socket() as sock, tempfile.TemporaryDirectory() as logs:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        tunnel_env = {
            key: value for key, value in os.environ.items() if key not in {"BOT_TOKEN", "DATABASE_URL"}
        }
        log = Path(logs) / "tunnel.log"
        with log.open("wb") as output:
            tunnel = await asyncio.create_subprocess_exec(
                binary,
                "tunnel",
                "--url",
                f"http://127.0.0.1:{port}",
                env=tunnel_env,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
        worker = None
        try:
            for _ in range(120):
                if tunnel.returncode is not None:
                    raise RuntimeError("HTTPS tunnel stopped during startup.")
                match = re.search(
                    r"https://[a-z0-9-]+\.trycloudflare\.com\b", log.read_text(errors="replace")
                )
                if match:
                    break
                await asyncio.sleep(0.5)
            else:
                raise RuntimeError("Timed out waiting for HTTPS tunnel.")
            url = match[0]
            os.environ["MINI_APP_URL"] = url
            qr = Path(os.environ["LOCALAPPDATA"]) / "PRCoins-TelegramReview" / "phone-qr.png"
            segno.make_qr(url + "/?" + urlencode({"qr": "phone-review"})).save(str(qr), scale=9)
            worker = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "apps.bot.main",
                env=dict(tunnel_env, BOT_TOKEN=token, DATABASE_URL=bot_db, MINI_APP_URL=url),
            )
            print(
                f"Telegram: https://t.me/{name}\nMain Mini App URL: {url}\nQR: {qr}\nStop: Ctrl+C", flush=True
            )
            await uvicorn.Server(
                uvicorn.Config(app, proxy_headers=False, access_log=False, limit_concurrency=160)
            ).serve(sockets=[sock])
        finally:
            for child in (worker, tunnel):
                if child is not None and child.returncode is None:
                    child.terminate()
                    await asyncio.wait_for(child.wait(), timeout=10)


if __name__ == "__main__":
    failure = Path(os.environ["LOCALAPPDATA"]) / "PRCoins-TelegramReview" / "startup-error.txt"
    failure.unlink(missing_ok=True)
    try:
        asyncio.run(serve())
    except Exception as error:
        frames = traceback.extract_tb(error.__traceback__)
        failure.write_text(
            "\n".join([type(error).__name__, *(f"{Path(f.filename).name}:{f.lineno}" for f in frames)]),
            encoding="utf-8",
        )
        if isinstance(error, (TelegramAPIError, ValueError)):
            sys.exit("Check the token and your Telegram connection.")
        sys.exit(f"Review startup failed. See {failure}")
