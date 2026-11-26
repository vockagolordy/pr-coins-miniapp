"""Owner-only first admin setup and emergency replacement by verified request code."""

import argparse
import asyncio

from fastapi import HTTPException
from sqlalchemy import text

from apps.api.team import close_application, locked_application, set_access
from packages.db.connection import create_engine


async def appoint(code, replace_id, reason):
    engine = create_engine()
    try:
        async with engine.begin() as db:
            if not await db.scalar(
                text("""
                SELECT pg_has_role(current_user,relowner,'USAGE') FROM pg_class WHERE oid='public.users'::regclass
            """)
            ):
                raise ValueError("Требуется подключение владельца таблиц.")
            await db.execute(text("SELECT pg_advisory_xact_lock(774211028)"))
            admins = (
                (
                    await db.execute(
                        text("""
                SELECT id FROM users WHERE role='admin' AND NOT access_disabled FOR UPDATE
            """)
                    )
                )
                .scalars()
                .all()
            )
            if replace_id is None and admins:
                raise ValueError("Действующий администратор уже назначен.")
            if replace_id is not None and replace_id not in admins:
                raise ValueError("Указанный действующий администратор не найден.")
            row = await locked_application(db, code)
            if row["requested_role"] != "organizer":
                raise ValueError("Для назначения админа нужна сверенная заявка организатора.")
            if replace_id is not None:
                await set_access(db, replace_id, None, True, reason)
            await close_application(db, row, None, "admin")
        return row["user_id"]
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("code", help="Номер заявки, сверенный с ответственным по известному контакту")
    parser.add_argument(
        "--replace-admin", type=int, metavar="USER_ID", help="Отключить прежнего админа по внутреннему ID"
    )
    parser.add_argument("--reason", help="Причина замены")
    args = parser.parse_args()
    if args.replace_admin is not None and not (args.reason or "").strip():
        parser.error("Для замены укажите --reason.")
    try:
        uid = asyncio.run(appoint(args.code.strip().upper(), args.replace_admin, args.reason))
    except (ValueError, HTTPException) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Назначен администратор, внутренний ID {uid}.")
