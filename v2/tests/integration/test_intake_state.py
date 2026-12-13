from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.enums import ActorType
from adlc.db.intake_state import (
    COST,
    RUN_FINISHED,
    RUN_PARKED,
    RUN_RESUMED,
    RUN_STARTED,
    IntakeState,
)
from adlc.db.tables import Event
from tests.conftest import Seed


def make(session: AsyncSession, seed: Seed, org: str = "a") -> IntakeState:
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)  # type: ignore[arg-type]
    return IntakeState(sessions, seed.org_a if org == "a" else seed.org_b)


async def test_nothing_happened_yet(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    state = make(session, seed)
    assert await state.active() == 0
    assert await state.spent_today() == Decimal("0")
    assert await state.paused() is False


async def test_active_counts_runs_by_their_latest_event(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    state = make(session, seed)
    await state.record_run("A-1", RUN_STARTED)
    await state.record_run("A-2", RUN_STARTED)
    await state.record_run("A-3", RUN_STARTED)
    assert await state.active() == 3
    await state.record_run("A-1", RUN_PARKED)  # waiting at a gate: not busy
    await state.record_run("A-2", RUN_FINISHED)  # over: not busy
    assert await state.active() == 1
    await state.record_run("A-1", RUN_RESUMED)  # a human answered: busy again
    assert await state.active() == 2


async def test_spent_today_adds_up_and_ignores_yesterday(session: AsyncSession, seed: Seed) -> None:
    session.add(
        Event(
            org_id=seed.org_a,
            actor_type=ActorType.agent,
            action=COST,
            source="intake",
            payload={"ticket": "A-1", "usd": "9.99"},
            created_at=datetime.now(UTC) - timedelta(days=2),
        )
    )
    await session.commit()
    state = make(session, seed)
    await state.record_cost("A-1", Decimal("0.10"))
    await state.record_cost("A-2", Decimal("0.25"))
    assert await state.spent_today() == Decimal("0.35")


async def test_pause_and_unpause(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    state = make(session, seed)
    await state.set_paused(True, by="sam")
    assert await state.paused() is True
    await state.set_paused(False, by="sam")
    assert await state.paused() is False


async def test_another_org_is_not_counted(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    mine, theirs = make(session, seed, "a"), make(session, seed, "b")
    await theirs.record_run("B-1", RUN_STARTED)
    await theirs.record_cost("B-1", Decimal("5"))
    await theirs.set_paused(True, by="x")
    assert await mine.active() == 0
    assert await mine.spent_today() == Decimal("0")
    assert await mine.paused() is False


async def test_parked_tickets_are_the_ones_waiting_at_a_gate(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    state = make(session, seed)
    for key in ("A-1", "A-2", "A-3"):
        await state.record_run(key, RUN_STARTED)
    await state.record_run("A-1", RUN_PARKED)
    await state.record_run("A-2", RUN_PARKED)
    await state.record_run("A-2", RUN_RESUMED)  # answered: no longer waiting
    await state.record_run("A-3", RUN_FINISHED)
    assert await state.parked_tickets() == ["A-1"]
    assert await state.busy_tickets() == ["A-2"]
    assert await make(session, seed, "b").parked_tickets() == []


async def test_parked_since_is_the_time_it_stopped_at_the_gate(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    state = make(session, seed)
    await state.record_run("A-1", RUN_STARTED)
    assert await state.parked_since("A-1") is None
    await state.record_run("A-1", RUN_PARKED)
    when = await state.parked_since("A-1")
    assert when is not None and when.tzinfo is not None
    await state.record_run("A-1", RUN_RESUMED)
    assert await state.parked_since("A-1") is None
    assert await state.parked_since("never-seen") is None
