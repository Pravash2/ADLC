"""Store an incoming webhook as an event, once.

events has a unique (org_id, dedupe_key), so Jira delivering the same webhook twice (it
retries on timeouts) leaves one row, and only the first delivery rings the doorbell.
"""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.enums import ActorType
from adlc.db.repos import add_event
from adlc.db.wake import ring


async def record_webhook(
    sessions: async_sessionmaker[AsyncSession],
    org_id: uuid.UUID,
    dedupe_key: str,
    issue_key: str,
    event: str,
) -> bool:
    """True if this delivery is new (stored, runner woken), False if we had it already."""
    async with sessions() as session:
        try:
            async with session.begin_nested():  # a savepoint: a duplicate undoes only this part
                await add_event(
                    session,
                    org_id,
                    actor_type=ActorType.webhook,
                    action="webhook.jira",
                    source="webhook",
                    dedupe_key=dedupe_key,
                    payload={"issue": issue_key, "event": event},
                )
        except IntegrityError:
            return False
        await ring(session, issue_key)
        await session.commit()  # the event is stored and the notification goes out together
        return True
