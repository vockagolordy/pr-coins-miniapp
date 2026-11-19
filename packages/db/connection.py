import os

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def create_engine() -> AsyncEngine:
    return create_async_engine(
        os.environ["DATABASE_URL"],
        pool_pre_ping=True,
        connect_args={"timeout": 3, "server_settings": {"timezone": "Europe/Moscow"}},
    )
