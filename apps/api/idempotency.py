import hashlib
import json
from dataclasses import dataclass
from typing import Annotated

from fastapi import Header
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from apps.api.auth import denied

Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


@dataclass
class Mutation:
    db: AsyncConnection
    params: dict
    cached: dict | None

    async def remember(self, result: BaseModel):
        await self.db.execute(
            text("""
            INSERT INTO idempotency_keys(user_id,action,key,request_hash,result)
            VALUES (:actor,:action,:key,:digest,CAST(:result AS jsonb))
        """),
            {**self.params, "result": result.model_dump_json()},
        )


async def begin_mutation(db, actor, action, key, record_id, payload):
    fingerprint = json.dumps([record_id, payload.model_dump(mode="json", exclude_unset=True)], sort_keys=True)
    params = {
        "actor": actor,
        "action": action,
        "key": key,
        "digest": hashlib.sha256(fingerprint.encode()).digest(),
    }
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock,0))"),
        {"lock": json.dumps([actor, action, key])},
    )
    row = (
        (
            await db.execute(
                text("""
        SELECT request_hash,result FROM idempotency_keys WHERE user_id=:actor AND action=:action AND key=:key
    """),
                params,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row and row["request_hash"] != params["digest"]:
        raise denied(409, "key_reused", "Ключ повтора уже использован для другого запроса.")
    return Mutation(db, params, row["result"] if row else None)
