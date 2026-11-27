import base64
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

TELEGRAM_KEY = Ed25519PublicKey.from_public_bytes(
    bytes.fromhex("e7bf03a2fa4602af4580703d88dda5bb59f32ed8b02a56c187fe7d34caed242d")
)


@dataclass(frozen=True)
class Launch:
    user_id: int
    username: str | None
    auth_date: datetime
    fingerprint: bytes

    @property
    def expires_at(self) -> datetime:
        return self.auth_date + timedelta(seconds=301)


def validate_launch(init_data: str, *, bot_id: str, local_key: str | None = None) -> Launch:
    pairs = parse_qsl(
        init_data, keep_blank_values=True, strict_parsing=True, max_num_fields=64, errors="strict"
    )
    fields = dict(pairs)
    if len(fields) != len(pairs) or any(
        not re.fullmatch(r"[a-zA-Z0-9_]+", k) or "\n" in v or "\r" in v for k, v in pairs
    ):
        raise ValueError("Malformed Telegram data")
    digest = fields.pop("hash", "")
    if local_key is not None:
        check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
        secret = hmac.digest(b"WebAppData", local_key.encode(), hashlib.sha256)
        expected = hmac.digest(secret, check_string.encode(), hashlib.sha256).hex()
        if not hmac.compare_digest(expected.encode(), digest.encode()):
            raise ValueError("Invalid local signature")
    else:
        signature = fields.pop("signature", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{86}(?:==)?", signature):
            raise ValueError("Malformed Telegram signature")
        check_string = bot_id + ":WebAppData\n" + "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
        try:
            TELEGRAM_KEY.verify(base64.urlsafe_b64decode(signature[:86] + "=="), check_string.encode())
        except InvalidSignature:
            raise ValueError("Invalid Telegram signature") from None
    auth_date = int(fields.get("auth_date", ""))
    age = int(time.time()) - auth_date
    if not -30 <= age <= 300:
        raise ValueError("Invalid Telegram timestamp")
    user = json.loads(fields.get("user", "null"))
    uid = user.get("id") if isinstance(user, dict) else None
    if type(uid) is not int or not 0 < uid < 2**63:
        raise ValueError("Invalid Telegram user")
    username = user.get("username")
    if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,32}", username):
        username = None
    # The unsigned hash, parameter ordering and encoding must not change the replay identity.
    return Launch(
        user_id=uid,
        username=username,
        auth_date=datetime.fromtimestamp(auth_date, UTC),
        fingerprint=hashlib.sha256(check_string.encode()).digest(),
    )
