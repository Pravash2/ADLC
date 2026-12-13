from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.config import load_config
from adlc.core.models import GateAnswer, Ticket
from adlc.db.intake_state import IntakeState
from adlc.db.tables import Event
from adlc.graph.build import build_graph
from adlc.graph.lifecycle import resume_tracked, start_tracked
from adlc.graph.state import Deps
from tests.conftest import Seed

TICKET = Ticket(key="BUG-7", summary="crash", status="ready-for-agent")


async def actions(session: AsyncSession, seed: Seed) -> list[str]:
    stmt = select(Event.action).where(Event.org_id == seed.org_a).order_by(Event.id)
    return list((await session.execute(stmt)).scalars().all())


def make(session: AsyncSession, seed: Seed) -> tuple[Any, IntakeState]:
    graph = build_graph(Deps(config=load_config(), llms={}), InMemorySaver())
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)  # type: ignore[arg-type]
    return graph, IntakeState(sessions, seed.org_a)


async def test_a_run_parked_at_a_gate_is_not_busy(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    graph, state = make(session, seed)
    await start_tracked(graph, state, TICKET)
    assert await state.active() == 0  # waiting at Gate 1 for a human
    assert await actions(session, seed) == ["run.started", "run.parked"]


async def test_the_whole_life_of_a_run_is_in_the_events(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    graph, state = make(session, seed)
    await start_tracked(graph, state, TICKET)
    await resume_tracked(graph, state, "BUG-7", GateAnswer(approve=True, by="sam"))
    await resume_tracked(graph, state, "BUG-7", GateAnswer(merged=True, by="sam"))
    assert await actions(session, seed) == [
        "run.started",
        "run.parked",  # Gate 1
        "run.resumed",
        "run.parked",  # Gate 2
        "run.resumed",
        "run.finished",
    ]
    assert await state.active() == 0
