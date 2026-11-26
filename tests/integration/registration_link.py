"""Generate loopback-only review links for the stage 6.2 client."""

import argparse
import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import urlencode

PROFILES = {"participant": 990005, "volunteer": 990003, "organizer": 990002, "admin": 990001}


def link(role):
    fields = {
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": PROFILES[role]}),
        "query_id": secrets.token_hex(16),
    }
    check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    key = hmac.digest(b"WebAppData", os.environ["PRCOINS_REVIEW_KEY"].encode(), hashlib.sha256)
    fields["hash"] = hmac.digest(key, check.encode(), hashlib.sha256).hex()
    return "http://127.0.0.1:5173/?telegram&qr=demo-visit#" + urlencode({"demoData": urlencode(fields)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=PROFILES)
    print(link(parser.parse_args().role))
