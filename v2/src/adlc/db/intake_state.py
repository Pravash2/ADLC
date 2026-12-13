"""What intake needs to know, kept as events: who is busy, what we spent, are we paused.

Nothing here has its own table. Every fact is an append-only event, and the current answer is
found by reading the events back. Event actions used:

    run.started / run.resumed   the run is busy
    run.parked / run.finished   the run is not busy (waiting at a gate, or over)
    cost.charged                payload {"ticket": key, "usd": "0.12"}
    intake.paused / intake.unpaused
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.enums import ActorType
from adlc.db.repos import add_event
from adlc.db.tables import Event

RUN_STARTED = "run.started"
RUN_RESUMED = "run.resumed"
RUN_PARKED = "run.parked"
RUN_FINISHED = "run.finished"
RUN_ACTIONS = (RUN_STARTED, RUN_RESUMED, RUN_PARKED, RUN_FINISHED)
BUSY = (RUN_STARTED, RUN_RESUMED)
COST = "cost.charged"
PAUSED = "intake.paused"
UNPAUSED = "intake.unpaused"


def start_of_today() -> datetime:
    """Midnight UTC today. The day cap counts from here."""
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


class IntakeState:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], org_id: uuid.UUID) -> None:
        self._sessions = sessions
        self._org_id = org_id

    # ---- writes (given) ----

    async def record_run(self, ticket: str, action: str) -> None:
        async with self._sessions() as session:
            await add_event(
                session,
                self._org_id,
                actor_type=ActorType.agent,
                action=action,
                source="intake",
                payload={"ticket": ticket},
            )
            await session.commit()

    async def record_cost(self, ticket: str, usd: Decimal) -> None:
        async with self._sessions() as session:
            await add_event(
                session,
                self._org_id,
                actor_type=ActorType.agent,
                action=COST,
                source="intake",
                payload={"ticket": ticket, "usd": str(usd)},
            )
            await session.commit()

    async def set_paused(self, paused: bool, by: str) -> None:
        async with self._sessions() as session:
            await add_event(
                session,
                self._org_id,
                actor_type=ActorType.user,
                actor_id=by,
                action=PAUSED if paused else UNPAUSED,
                source="intake",
            )
            await session.commit()

    # ---- reads ----

    async def _latest_runs(self) -> dict[str, tuple[str, datetime]]:
        """Each ticket's newest run.* event: what it was, and when."""
        async with self._sessions() as session:
            stmt = (
                select(Event.action, Event.payload, Event.created_at)
                .where(Event.org_id == self._org_id, Event.action.in_(RUN_ACTIONS))
                .order_by(Event.id)
            )
            rows = (await session.execute(stmt)).all()
        return {payload["ticket"]: (action, when) for action, payload, when in rows}

    async def busy_tickets(self) -> list[str]:
        """Keys of the runs whose latest run.* event says busy. After a restart these are the
        runs that were cut off, because a clean stop always writes parked or finished."""
        return [t for t, (action, _) in (await self._latest_runs()).items() if action in BUSY]

    async def parked_tickets(self) -> list[str]:
        """Keys of the runs waiting at a gate."""
        latest = await self._latest_runs()
        return [t for t, (action, _) in latest.items() if action == RUN_PARKED]

    async def parked_since(self, ticket: str) -> datetime | None:
        """When this run stopped at the gate it is waiting at; None if it is not waiting."""
        action, when = (await self._latest_runs()).get(ticket, ("", None))
        return when if action == RUN_PARKED else None

    async def active(self) -> int:
        """How many runs are busy."""
        return len(await self.busy_tickets())

    async def spent_today(self) -> Decimal:
        async with self._sessions() as session:
            stmt = select(Event.payload).where(
                Event.org_id == self._org_id,
                Event.action == COST,
                Event.created_at >= start_of_today(),
            )
            payloads = (await session.execute(stmt)).scalars().all()
        return sum((Decimal(p["usd"]) for p in payloads), Decimal("0"))

    async def paused(self) -> bool:
        async with self._sessions() as session:
            stmt = (
                select(Event.action)
                .where(Event.org_id == self._org_id, Event.action.in_((PAUSED, UNPAUSED)))
                .order_by(Event.id.desc())
                .limit(1)
            )
            latest = (await session.execute(stmt)).scalar_one_or_none()
        return latest == PAUSED
