"""Run on a disposable migrated database without an active admin. Requires TEAM_TEST_OWNER_URL."""

import asyncio
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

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


async def check_role_reset(uid, admin_id, *, before_reset=False):
    engine = create_engine()
    try:
        if before_reset:
            try:
                async with engine.begin() as db:
                    await db.execute(
                        text("UPDATE users SET role=NULL,full_name=NULL,registered_at=NULL WHERE id=:uid"),
                        {"uid": uid},
                    )
            except IntegrityError:
                return
            raise AssertionError("Runtime role bypassed the identity trigger")
        async with engine.connect() as db:
            logs = (
                await db.execute(
                    text("""
                        SELECT a.actor_id,a.reason,a.old_values,a.new_values
                        FROM audit_log a JOIN user_logs l ON l.id=a.user_log_id
                        WHERE l.user_id=:uid AND l.event='participant_role_reset'
                          AND a.action=l.event AND l.actor_id=a.actor_id AND l.reason=a.reason
                    """),
                    {"uid": uid},
                )
            ).all()
            assert logs == [
                (
                    admin_id,
                    "Ошибочно выбрана роль",
                    {"role": "participant"},
                    {"role": None, "registered": False},
                )
            ]
            assert (
                await db.scalar(
                    text("SELECT count(*) FROM team_requests WHERE user_id=:uid AND status='withdrawn'"),
                    {"uid": uid},
                )
                == 1
            )
    finally:
        await engine.dispose()


async def seed_legacy_participant(uid):
    engine = create_engine()
    try:
        async with engine.begin() as db:
            await db.execute(text("UPDATE users SET role='participant' WHERE id=:uid"), {"uid": uid})
    finally:
        await engine.dispose()


def verify():
    with (
        patch.dict(os.environ, PRCOINS_REVIEW_KEY=TOKEN, MINI_APP_URL=ORIGIN),
        serve("local-test", "0") as server,
    ):

        def applicant(role, username=None):
            c = Client(server)
            tg = 2**40 + secrets.randbelow(2**35)
            uid = c.login(tg, username=username)["id"]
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
        org, oid, org_id, code = applicant("organizer", "Team_Organizer")
        (request,) = admin.call("/staff/team?view=pending")["items"]
        assert request["code"] == code and request["telegram_username"] == "Team_Organizer"
        decision(admin, code, "organizer")
        decision(admin, code, "organizer", 409)
        assert org.login(oid)["role"] == "organizer"
        second = Client(server)
        second.login(oid)

        vol, vid, vol_id, code = applicant("volunteer", "Team_Volunteer")
        for manager in (admin, org):
            (request,) = manager.call("/staff/team?view=pending")["items"]
            assert request["code"] == code and request["telegram_username"] == "Team_Volunteer"
        decision(org, code, "organizer", 403)
        decision(org, code, "volunteer")
        assert vol.login(vid, username="Team_Volunteer")["role"] == "volunteer"
        for member in (admin, org, vol):
            directory = member.call("/staff/team?view=members")
            assert {row["id"]: row["role"] for row in directory["items"]} == {
                org_id: "organizer",
                vol_id: "volunteer",
            }
            assert all("telegram_username" not in row for row in directory["items"])
        vol.call("/staff/qr")

        path = f"/staff/team/members/{org_id}/access"
        off = {"disabled": True, "reason": "Отзыв"}
        on = {"disabled": False, "reason": "Личность повторно проверена"}
        key = {"Idempotency-Key": "disable-organizer"}
        org.call(path, 403, off, **key)
        candidate, candidate_tg, candidate_id, another = applicant("organizer")
        (request,) = admin.call("/staff/team?view=pending")["items"]
        assert request["code"] == another and request["telegram_username"] is None
        assert another not in {r["code"] for r in org.call("/staff/team?view=pending")["items"]}
        decision(org, another, "reject", 403)
        vol.call("/staff/team?view=pending", 403)
        decision(vol, another, "reject", 403)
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
        for member in (org, vol):
            member.call(vol_path, 403, off, **key)
            member.call(vol_path, 403, on, **{"Idempotency-Key": "restore"})
        vol.call("/staff/qr")
        disable_volunteer = {"Idempotency-Key": "disable-volunteer"}
        admin.call(vol_path, data=off, **disable_volunteer)
        assert any(
            row["id"] == vol_id and row["disabled"] for row in org.call("/staff/team?view=members")["items"]
        )
        vol.call("/staff/qr", 401)
        vol.call("/staff/team?view=members", 401)
        admin.call(vol_path, data=on, **{"Idempotency-Key": "restore-volunteer"})
        assert vol.login(vid)["role"] == "volunteer"
        decision(admin, another, "reject")
        assert candidate.call("/me/team-request")["status"] == "rejected"
        again = candidate.call(
            "/me/team-request", data={"full_name": "Вторая заявка", "requested_role": "organizer"}
        )
        candidate.call(f"/me/team-request/{again['code']}/withdraw", data={})
        decision(admin, again["code"], "organizer", 409)
        candidate.call("/me/registration", data={"full_name": "Участник конкурса"})
        candidate.call("/staff/team?view=members", 403)
        candidate.call(
            "/me/team-request", 409, {"full_name": "Участник конкурса", "requested_role": "volunteer"}
        )

        reset = f"/staff/participants/{candidate_id}/reset-role"
        reason = {"reason": "Ошибочно выбрана роль"}
        reset_key = {"Idempotency-Key": "reset-participant-role"}
        extra_device = Client(server)
        assert extra_device.login(candidate_tg)["id"] == candidate_id
        org.call(reset, 403, reason, **reset_key)
        candidate.call(reset, 403, reason, **reset_key)
        admin.call(reset, 403, reason, **reset_key, **{"X-CSRF-Token": ""})
        admin.call(reset, 422, {"reason": " "}, **reset_key)
        asyncio.run(check_role_reset(candidate_id, admin_id, before_reset=True))
        assert admin.call(reset, data=reason, **reset_key) == {"user_id": candidate_id}
        assert admin.call(f"/staff/participants?q={candidate_tg}&include_unregistered=true") == []
        for c in (candidate, extra_device):
            c.call("/me", 401)
        profile = candidate.login(candidate_tg)
        assert profile["id"] == candidate_id and profile["telegram_id"] == candidate_tg
        assert profile["role"] is profile["registered_at"] is profile["full_name"] is None
        assert candidate.call("/me/team-request")["status"] == "withdrawn"
        ticket = candidate.call(
            "/me/team-request", data={"full_name": "Исправленная заявка", "requested_role": "organizer"}
        )
        decision(admin, ticket["code"], "organizer")
        assert admin.call(reset, data=reason, **reset_key) == {"user_id": candidate_id}
        assert candidate.login(candidate_tg)["role"] == "organizer"
        asyncio.run(check_role_reset(candidate_id, admin_id))

        legacy, legacy_tg = Client(server), 2**40 + secrets.randbelow(2**35)
        legacy_id = legacy.login(legacy_tg)["id"]
        asyncio.run(seed_legacy_participant(legacy_id))
        lookup = f"/staff/participants?q={legacy_tg}"
        assert admin.call(lookup) == []
        assert org.call(lookup + "&include_unregistered=true") == []
        (draft,) = admin.call(lookup + "&include_unregistered=true")
        assert draft["id"] == legacy_id and not draft["registered"]
        admin.call(
            f"/staff/participants/{legacy_id}/reset-role", data=reason, **{"Idempotency-Key": "reset-draft"}
        )
        assert legacy.login(legacy_tg)["role"] is None

        active, active_tg = Client(server), 2**40 + secrets.randbelow(2**35)
        active_id = active.login(active_tg)["id"]
        active.call("/me/registration", data={"full_name": "Участник с коинами"})
        admin.call(
            "/staff/transactions",
            201,
            {"user_id": active_id, "amount": 1, "reason": "Начисление"},
            **{"Idempotency-Key": "test-award"},
        )
        refused = admin.call(
            f"/staff/participants/{active_id}/reset-role", 409, reason, **{"Idempotency-Key": "reset-active"}
        )
        assert refused["detail"]["code"] == "participant_has_history"
        assert active.call("/me")["role"] == "participant"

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
    print("Team applications, permissions, role reset, bootstrap, recovery and two-device revocation passed.")


if __name__ == "__main__":
    verify()
