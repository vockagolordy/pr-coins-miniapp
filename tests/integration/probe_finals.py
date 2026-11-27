"""Run once against a fresh event fixture and a restricted runtime login."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from xml.etree.ElementTree import fromstring
from zipfile import ZipFile

from sqlalchemy import text

from apps.api.finals import Candidate, allocate
from packages.db.connection import create_engine
from tests.integration.probe_auth import ORIGIN, TOKEN, Client
from tests.integration.probe_awards import write
from tests.integration.probe_ranking import seed
from tests.integration.probe_server import serve

PATH = "/staff/finals"


async def check_journal():
    engine = create_engine()
    try:
        async with engine.connect() as db:
            assert (
                await db.scalar(
                    text("SELECT count(*) FROM contest_results WHERE export_snapshot IS NOT NULL")
                )
                == 1
            )
            assert (
                await db.scalar(
                    text("""
                SELECT count(*) FROM user_logs u JOIN audit_log a ON a.user_log_id=u.id
                WHERE a.action=u.event AND u.event='prize_awarded'
            """)
                )
                == 10
            )
    finally:
        await engine.dispose()


def sheet_rows(data, sheet):
    ns = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with ZipFile(BytesIO(data)) as archive:
        assert archive.testzip() is None
        strings = ["".join(node.itertext()) for node in fromstring(archive.read("xl/sharedStrings.xml"))]
        root = fromstring(archive.read(f"xl/worksheets/sheet{sheet}.xml"))
        assert not root.findall(".//x:f", ns)
        return [
            [
                strings[int(v.text)] if cell.get("t") == "s" else int(v.text)
                for cell in row
                for v in cell.findall("x:v", ns)
            ]
            for row in root.findall(".//x:sheetData/x:row", ns)
        ]


def verify():
    a = Candidate(id=1, full_name="A", balance=10)
    b = Candidate(id=2, full_name="B", balance=10)
    c = Candidate(id=3, full_name="C", balance=1)
    for candidates, expected in [([], []), ([a], [10]), ([a, b], [10, 10]), ([c, b, a], [10, 10, 1])]:
        places = allocate(candidates)
        assert [row.place for row in places] == list(range(1, len(expected) + 1))
        assert [row.winner.balance for row in places] == expected
        assert len({row.winner.id for row in places}) == len(places)
    asyncio.run(seed())
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        admin, org, vol, user = [Client(server) for _ in range(4)]
        for i, client in enumerate([admin, org, vol, user], 990001):
            client.login(i)
        rival = Client(server)
        rival.login(990002)
        payload = {}
        for client in (vol, user):
            write(client, PATH, payload, 403)
            client.call(PATH, 403)
        user.call("/me/finals", 404)
        org.call(PATH + "/export.xlsx", 404)
        for client in (vol, user):
            client.call(PATH + "/export.xlsx", 403)
            write(client, PATH + "/publish", {}, 403)
        uid = user.call("/me")["id"]
        pid = org.call("/staff/activities")[0]["id"]
        write(
            org, "/staff/transactions", {"user_id": uid, "activity_id": pid, "amount": 12, "reason": "Demo"}
        )
        for kind in ("clip", "story"):
            p = write(user, "/me/posts", {"kind": kind, "url": f"https://vk.com/{kind}-12_1"})
            write(org, f"/staff/posts/{p['id']}/decision", {"decision": "approve"}, 200)
        write(admin, f"/staff/participants/{uid}/block", {"blocked": True, "reason": "Demo"}, 200)
        keys = [uuid4().hex, uuid4().hex]
        with ThreadPoolExecutor() as pool:
            results = list(
                pool.map(
                    lambda args: write(args[0], PATH, payload, (201, 409), args[1]), zip((admin, rival), keys)
                )
            )
        result = next(r for r in results if "id" in r)
        assert len([r for r in results if "id" in r]) == 1
        assert (
            write((admin, rival)[results.index(result)], PATH, payload, 201, keys[results.index(result)])
            == result
        )
        winners = result["winners"]
        assert [w["place"] for w in winners] == list(range(1, 11))
        assert [w["winner"]["balance"] for w in winners] == [100, 100, 90, 80, 70, 60, 50, 40, 30, 20]
        assert len({w["winner"]["id"] for w in winners}) == 10
        assert len(result["candidates"]) == 12
        assert uid not in [p["id"] for p in result["candidates"]]
        assert result["recorded_at"].endswith("+03:00")
        write(admin, f"/staff/participants/{uid}/block", {"blocked": False, "reason": "Demo"}, 200)
        write(org, "/staff/transactions", {"user_id": uid, "amount": 200, "reason": "After cutoff"})
        assert admin.call(PATH)["winners"] == winners
        user.call("/me/finals", 404)
        assert org.call(PATH)["published_at"] is None
        with org.browser.open(server + "/api/v1" + PATH + "/export.xlsx") as response:
            assert response.headers["Cache-Control"] == "no-store"
            data = response.read()
        rows = sheet_rows(data, 1)
        header = rows[2]
        people = rows[3:]
        assert len(people) == 13
        person = next(r for r in people if r[1] == "990004")
        assert (
            person[2:6] == [18, 1, 1, "Да"]
            and person[next(i for i, v in enumerate(header) if v.endswith(f"№{pid}"))] == 12
        )
        assert sum(r[2] for r in people) == 18 + 100 + 100 + 90 + 80 + 70 + 60 + 50 + 40 + 30 + 20 + 20
        title, columns, *top = sheet_rows(data, 2)
        assert title == ["Топ-10 форума"] and columns == ["Место", "Участник", "Баланс"]
        assert top == [[w["place"], w["winner"]["full_name"], w["winner"]["balance"]] for w in winners]
        if dest := os.getenv("FINALS_SAMPLE_PATH"):
            Path(dest).write_bytes(data)
        with ThreadPoolExecutor() as pool:
            dates = list(
                pool.map(
                    lambda client: write(client, PATH + "/publish", {}, 200)["published_at"], (admin, rival)
                )
            )
        assert dates[0] == dates[1] == org.call(PATH)["published_at"]
        public = user.call("/me/finals")
        assert public["published_at"] == dates[0]
        assert [(w["place"], w["balance"]) for w in public["winners"]] == [(r[0], r[2]) for r in top]
        assert all(set(w) == {"place", "name", "balance", "own"} and not w["own"] for w in public["winners"])
        winner = Client(server)
        winner.login(next(int(r[1]) for r in people if r[0] == top[0][1]))
        assert winner.call("/me/finals")["winners"][0]["own"]
        asyncio.run(check_journal())
    print("Top 10, tie-breaking, award journals and immutable snapshots verified.")


if __name__ == "__main__":
    verify()
