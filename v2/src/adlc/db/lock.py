"""One runner at a time, enforced by Postgres."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

RUNNER_LOCK_KEY = 71_001  # any fixed number; every runner must use the same one


class AlreadyRunning(Exception):
    """Another runner holds the lock."""


@asynccontextmanager
async def runner_lock(engine: AsyncEngine) -> AsyncIterator[None]:
    async with engine.connect() as conn:
        got = (
            await conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": RUNNER_LOCK_KEY})
        ).scalar_one()
        if not got:
            raise AlreadyRunning("another runner is already running")
        try:
            yield
        finally:
            await conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": RUNNER_LOCK_KEY})
