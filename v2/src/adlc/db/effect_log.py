"""The done list for outside writes, kept in the events table (see graph/effects.py).

events has a unique (org_id, dedupe_key), so the database itself refuses a second row for the
same write. Each call opens its own short session and commits, so the key is on disk as soon as
record() returns, even if the process dies a moment later.
"""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.enums import ActorType
from adlc.db.repos import add_event, event_exists


class PostgresEffectLog:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], org_id: uuid.UUID) -> None:
        self._sessions = sessions
        self._org_id = org_id

    async def seen(self, key: str) -> bool:
        async with self._sessions() as session:
            return await event_exists(session, self._org_id, key)

    async def record(self, key: str) -> None:
        # TODO(pravash): write one event with dedupe_key=key (actor_type=ActorType.agent,
        #   action="effect", source="graph") and commit.
        #   If the key is already there (IntegrityError), that is fine: someone recorded it
        #   first. Swallow it and return, do not crash the run.
        #   — hint: async with self._sessions() as session; use session.begin_nested() around
        #   add_event so a duplicate rolls back only that part; then await session.commit()
        async with self._sessions() as session:
            try:
                async with session.begin_nested():
                    await add_event(
                        session,
                        self._org_id,
                        actor_type=ActorType.agent,
                        action="effect",
                        source="graph",
                        dedupe_key=key,
                    )
            except IntegrityError:
                return
            await session.commit()
