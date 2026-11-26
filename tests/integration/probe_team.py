"""Run on a disposable migrated database without an active admin. Requires TEAM_TEST_OWNER_URL."""

import asyncio
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from sqlalchemy import text

from packages.db.connection import create_engine
from packages.db.team_admin import appoint
from tests.integration.probe_auth import ORIGIN, TOKEN, Client, launch_data
from tests.integration.probe_server import serve


def owner_appoint(code, previous=None):
    with patch.dict(os.environ, DATABASE_URL=os.environ["TEAM_TEST_OWNER_URL"]):
        return asyncio.run(appoint(code, previous, "Передача дежурства"))


async def check_audit(uid):
    engine = create_engine()
    try:
        async with engine.connect() as db:
            rows = (
                await db.execute(
                    text("""
                SELECT a.action,a.actor_id FROM audit_log a JOIN user_logs u ON u.id=a.user_log_id
                WHERE u.user_id=:id AND a.action IN ('role_assigned','access_disabled','access_restored')
                ORDER BY a.id
            """),
                    {"id": uid},
                )
            ).all()
            assert [r.action for r in rows] == ["role_assigned", "access_disabled", "access_restored"]
            assert all(r.actor_id is not None for r in rows)
    finally:
        await engine.dispose()


def verify():
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):

        def applicant(role):
            c = Client(server)
            tg = 2**40 + secrets.randbelow(2**35)
            uid = c.login(tg)["id"]
            payload = {"full_name": "Тест команды", "requested_role": role}
            ticket = c.call("/me/team-request", data=payload)
            assert c.call("/me/team-request", data=payload) == ticket
            assert c.call("/me/team-request") == ticket
            assert c.call("/me")["role"] is None
            c.call("/me/registration", 409, {"full_name": "Конкурс"})
            c.call("/staff/team?view=members", 403)
            return c, tg, uid, ticket["code"]

        def decision(c, code, result, status=200):
            return c.call(f"/staff/team/requests/{code}/decision", status, {"result": result})

        admin, aid, admin_id, code = applicant("organizer")
        try:
            asyncio.run(appoint(code, None, None))
        except ValueError:
            pass
        else:
            raise AssertionError("Runtime DB role granted bootstrap")
        assert owner_appoint(code) == admin_id
        admin.call("/me", 401)
        assert admin.login(aid)["role"] == "admin"
        org, oid, org_id, code = applicant("organizer")
        assert code in {r["code"] for r in admin.call("/staff/team?view=pending")["items"]}
        decision(admin, code, "organizer")
        decision(admin, code, "organizer", 409)
        assert org.login(oid)["role"] == "organizer"
        second = Client(server)
        second.login(oid)

        vol, vid, vol_id, code = applicant("volunteer")
        decision(org, code, "organizer", 403)
        decision(org, code, "volunteer")
        assert vol.login(vid)["role"] == "volunteer"
        vol.call("/staff/team?view=members", 403)
        vol.call("/staff/qr")
        assert all(r["role"] == "volunteer" for r in org.call("/staff/team?view=members")["items"])

        path = f"/staff/team/members/{org_id}/access"
        off = {"disabled": True, "reason": "Отзыв"}
        on = {"disabled": False, "reason": "Личность повторно проверена"}
        key = {"Idempotency-Key": "disable-organizer"}
        org.call(path, 403, off, **key)
        candidate, _, _, another = applicant("organizer")
        assert another not in {r["code"] for r in org.call("/staff/team?view=pending")["items"]}
        decision(org, another, "reject", 403)
        # An independent decision and revocation serialize on the organizer identity.
        _, _, _, racing = applicant("volunteer")
        with ThreadPoolExecutor() as pool:
            f = pool.submit(decision, second, racing, "volunteer", (200, 401))
            admin.call(path, data=off, **key)
            f.result()
        for c in (org, second):
            c.call("/staff/team?view=members", 401)
            decision(c, another, "reject", 401)
            c.call("/auth/telegram", 403, {"initData": launch_data(oid)})
        admin.call(path, data=on, **{"Idempotency-Key": "restore"})
        admin.call(path, data=off, **key)
        second.call("/me", 401)
        assert org.login(oid)["role"] == "organizer"
        asyncio.run(check_audit(org_id))

        vol_path = f"/staff/team/members/{vol_id}/access"
        org.call(vol_path, data=off, **key)
        org.call(vol_path, 403, on, **{"Idempotency-Key": "restore"})
        vol.call("/staff/qr", 401)
        decision(admin, another, "reject")
        assert candidate.call("/me/team-request")["status"] == "rejected"
        again = candidate.call(
            "/me/team-request", data={"full_name": "Вторая заявка", "requested_role": "organizer"}
        )
        candidate.call(f"/me/team-request/{again['code']}/withdraw", data={})
        decision(admin, again["code"], "organizer", 409)
        candidate.call("/me/registration", data={"full_name": "Участник конкурса"})
        candidate.call(
            "/me/team-request", 409, {"full_name": "Участник конкурса", "requested_role": "volunteer"}
        )

        replacement, rid, _, code = applicant("organizer")
        try:
            owner_appoint(code)
        except ValueError:
            pass
        else:
            raise AssertionError("Second bootstrap succeeded")
        owner_appoint(code, admin_id)
        assert replacement.login(rid)["role"] == "admin"
        admin.call("/me", 401)
        admin.call("/auth/telegram", 403, {"initData": launch_data(aid)})
    print(
        "Team applications, permissions, bootstrap, recovery, concurrent operations and two-device revocation passed."
    )


if __name__ == "__main__":
    verify()
