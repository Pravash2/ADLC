"""A doorbell between processes, built on Postgres LISTEN / NOTIFY.

The webhook process rings it (`ring`) after it stores an event. The runner listens
(`listen_for_wake`) and polls at once instead of waiting out its sleep. Polling stays the
fallback: a ring can be lost (listener down, network blip), and the next poll finds the work
anyway. The message carries no instructions; the runner always re-reads the tracker.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg  # type: ignore[import-untyped]  # asyncpg ships no type hints
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from adlc.graph.checkpoint import psycopg_url  # "postgresql+asyncpg://" -> "postgresql://"

WAKE_CHANNEL = "adlc_wake"


async def ring(session: AsyncSession, message: str) -> None:
    """Queue a notification. Postgres delivers it when the session's transaction commits, so a
    rolled-back event never wakes anyone."""
    await session.execute(
        text("SELECT pg_notify(:channel, :message)"),
        {"channel": WAKE_CHANNEL, "message": message},
    )


@asynccontextmanager
async def listen_for_wake(database_url: str, wake: asyncio.Event) -> AsyncIterator[bool]:
    """Set `wake` whenever someone rings. Yields False if listening is not possible, so the
    runner carries on with plain polling."""
    try:
        conn = await asyncpg.connect(psycopg_url(database_url))
    except (OSError, asyncpg.PostgresError) as error:
        print(f"wake-up listener unavailable ({type(error).__name__}); polling only")
        yield False
        return
    try:
        await conn.add_listener(WAKE_CHANNEL, lambda *_: wake.set())
        yield True
    finally:
        await conn.close()
