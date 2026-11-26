"""Stage 13.1 rehearsal. Run once on a fresh copy of event_fixture.sql."""

import asyncio
import os
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tests.integration.probe_auth import ORIGIN, TOKEN, Client
from tests.integration.probe_awards import write
from tests.integration.probe_finals import PRIZES, sheet_rows
from tests.integration.probe_posts import prepare
from tests.integration.probe_server import serve


def verify():
    asyncio.run(prepare())
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):
        admin, organizer, volunteer, participant = [Client(server) for _ in range(4)]
        for telegram_id, staff in enumerate((admin, organizer, volunteer), 990001):
            staff.login(telegram_id)
        uid = participant.login(990005)["id"]
        path = "/staff/qr/demo-visit"
        write(organizer, path + "/start", {"seconds": 300}, 200)
        shown = next(row for row in volunteer.call("/staff/qr") if row["code"] == "demo-visit")
        with volunteer.browser.open(server + "/api/v1" + path + "/image") as image:
            assert image.read(8) == b"\x89PNG\r\n\x1a\n"
        code = parse_qs(urlsplit(shown["url"]).query)["qr"][0]
        claim = f"/qr/{code}/claim"
        post = {"kind": "clip", "url": "https://vk.com/clip-12_13"}
        for action, body in [(claim, {}), ("/me/posts", post)]:
            write(participant, action, body, 403)
        participant.call("/me/registration", data={"full_name": "Анна Демонстрационная"})
        assert participant.call("/me/balance")["balance"] == 0
        assert write(participant, claim, {}, 200)["outcome"] == "awarded"
        assert write(participant, claim, {}, 200)["outcome"] == "already_awarded"
        request = write(participant, "/me/posts", post)
        write(organizer, f"/staff/posts/{request['id']}/decision", {"decision": "approve"}, 200)
        manual = write(admin, "/staff/transactions", {"user_id": uid, "amount": 3, "reason": "Помощь"})
        write(
            organizer, f"/staff/transactions/{manual['transaction']['id']}/cancel", {"reason": "Ошибка"}, 200
        )
        block = f"/staff/participants/{uid}/block"
        write(admin, block, {"blocked": True, "reason": "Проверка"}, 200)
        assert uid not in [row["id"] for row in organizer.call("/staff/ranking")]
        write(participant, "/me/posts", post, 409)
        write(admin, block, {"blocked": False, "reason": "Проверка завершена"}, 200)
        history = participant.call("/me/history")
        balance = participant.call("/me/balance")["balance"]
        assert balance == sum(row["amount"] for row in history if row["status"] == "completed") == 15
        result = write(organizer, "/staff/finals", {"prizes": PRIZES})
        assert result["winners"][0]["winner"]["id"] == uid
        participant.call("/me/finals", 404)
        with admin.browser.open(server + "/api/v1/staff/finals/export.xlsx") as response:
            person = next(row for row in sheet_rows(response.read(), 1)[3:] if row[1] == "990005")
            assert person[2] == balance
        write(admin, "/staff/finals/publish", {}, 200)
        assert participant.call("/me/finals")["winners"][0]["own"]
    print("Four-role rehearsal passed: registration, shared QR, ledger, moderation, block, prize and XLSX.")


if __name__ == "__main__":
    verify()
