import asyncio
from datetime import UTC, datetime
from time import monotonic

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

BODY_LIMIT = 96 * 1024
BODY_TIMEOUT = 10
CONCURRENCY = 128
LOGIN_BURST = 120
LOGINS_PER_SECOND = 20


class RequestLimits:
    def __init__(self, app: ASGIApp):
        self.app = app
        self.active = 0
        self.login_tokens = float(LOGIN_BURST)
        self.last_refill = monotonic()

    def allow_login(self):
        now = monotonic()
        self.login_tokens = min(LOGIN_BURST, self.login_tokens + (now - self.last_refill) * LOGINS_PER_SECOND)
        self.last_refill = now
        if self.login_tokens < 1:
            return False
        self.login_tokens -= 1
        return True

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or not scope["path"].startswith(("/api/", "/health/")):
            await self.app(scope, receive, send)
            return
        if self.active >= CONCURRENCY:
            await reject(scope, receive, send, 503, "api_busy", "Сервис занят. Повторите запрос.", retry=True)
            return
        self.active += 1
        try:
            await self.handle(scope, receive, send)
        finally:
            self.active -= 1

    async def handle(self, scope: Scope, receive: Receive, send: Send):
        body = bytearray()
        try:
            async with asyncio.timeout(BODY_TIMEOUT):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(chunk) > BODY_LIMIT - len(body):
                        await reject(scope, receive, send, 413, "body_too_large", "Запрос слишком большой.")
                        return
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        break
        except TimeoutError:
            await reject(scope, receive, send, 408, "body_timeout", "Время загрузки запроса истекло.")
            return
        scope.setdefault("state", {})["body_received_at"] = datetime.now(UTC)
        login = scope["method"] == "POST" and scope["path"].rstrip("/") == "/api/v1/auth/telegram"
        if login and not self.allow_login():
            await reject(
                scope, receive, send, 429, "login_busy", "Слишком много входов. Повторите запрос.", retry=True
            )
            return

        async def received():
            nonlocal body
            if body is not None:
                data, body = bytes(body), None
                return {"type": "http.request", "body": data}
            return await receive()

        await self.app(scope, received, send)


async def reject(scope, receive, send, status, code, message, *, retry=False):
    response = JSONResponse(
        {"detail": {"code": code, "message": message}},
        status_code=status,
        headers={"Retry-After": "1"} if retry else None,
    )
    await response(scope, receive, send)
