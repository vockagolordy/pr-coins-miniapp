import hashlib
import hmac
import json
import re
import time
from urllib.parse import parse_qsl


def telegram_user_id(init_data: str, bot_token: str) -> int:
    pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True,
                      max_num_fields=64, errors="strict")
    fields = dict(pairs)
    if len(fields) != len(pairs) or any(
        not re.fullmatch(r"[a-zA-Z0-9_]+", k) or "\n" in v or "\r" in v for k, v in pairs
    ):
        raise ValueError("Malformed Telegram data")
    signature = fields.pop("hash", "")
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.digest(b"WebAppData", bot_token.encode(), hashlib.sha256)
    expected = hmac.digest(secret, check_string.encode(), hashlib.sha256).hex()
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        raise ValueError("Invalid Telegram signature")
    age = int(time.time()) - int(fields.get("auth_date", ""))
    if not -30 <= age <= 300:
        raise ValueError("Invalid Telegram timestamp")
    user = json.loads(fields.get("user", "null"))
    uid = user.get("id") if isinstance(user, dict) else None
    if type(uid) is not int or not 0 < uid < 2**63:
        raise ValueError("Invalid Telegram user")
    return uid
