"""Verify request bounds and Ed25519 validation with an isolated signing key."""

import asyncio
import base64
import json
from datetime import UTC, datetime
from unittest.mock import patch
from urllib.parse import urlencode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from apps.api import request_limits, telegram_auth


def verify_signature():
    signer = Ed25519PrivateKey.generate()
    fields = {"auth_date": str(int(datetime.now(UTC).timestamp())), "user": '{"id":123}', "query_id": "test"}
    check = "12345:WebAppData\n" + "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    signature = base64.urlsafe_b64encode(signer.sign(check.encode())).decode().rstrip("=")
    with patch.object(telegram_auth, "TELEGRAM_KEY", signer.public_key()):
        launch = telegram_auth.validate_launch(urlencode(dict(fields, signature=signature)), bot_id="12345")
        assert launch.user_id == 123
        reordered = list(reversed(list(fields.items()))) + [
            ("signature", signature + "=="),
            ("hash", "ignored"),
        ]
        assert telegram_auth.validate_launch(urlencode(reordered), bot_id="12345") == launch
        try:
            telegram_auth.validate_launch(urlencode(dict(fields, signature=signature)), bot_id="54321")
        except ValueError:
            pass
        else:
            raise AssertionError("Signature accepted for a different bot")


async def verify_middleware():
    async def app(scope, receive, send):
        message = await receive()
        assert message["body"] == b"1234"
        assert scope["state"]["body_received_at"] >= sent_at
        await send({"type": "http.response.start", "status": 200})

    limits = request_limits.RequestLimits(app)

    async def request(chunks, *, delay=0):
        events = iter(chunks)
        output = []

        async def receive():
            await asyncio.sleep(delay)
            return next(events)

        async def send(message):
            output.append(message)

        scope = {"type": "http", "path": "/api/v1/auth/telegram", "method": "POST", "state": {}}
        await limits(scope, receive, send)
        return output

    ok = [{"type": "http.request", "body": b"12", "more_body": True}, {"type": "http.request", "body": b"34"}]
    with patch.multiple(request_limits, BODY_LIMIT=4, BODY_TIMEOUT=0.1):
        sent_at = datetime.now(UTC)
        assert (await request(ok))[0]["status"] == 200
        over = await request([ok[0], {"type": "http.request", "body": b"345"}])
        assert over[0]["status"] == 413
        assert json.loads(over[1]["body"])["detail"]["code"] == "body_too_large"
        assert (await request(ok, delay=0.2))[0]["status"] == 408
        limits.login_tokens = 0
        with patch.object(request_limits, "LOGINS_PER_SECOND", 0):
            assert (await request(ok))[0]["status"] == 429
        limits.active = request_limits.CONCURRENCY
        assert (await request(ok))[0]["status"] == 503


if __name__ == "__main__":
    verify_signature()
    asyncio.run(verify_middleware())
    print("Telegram signature verification and HTTP request limits passed.")
