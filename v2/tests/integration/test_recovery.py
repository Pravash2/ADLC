from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from adlc.adapters.tracker.file import FileTracker, scenario_tickets
from adlc.cli import run_cli
from adlc.core.config import load_config
from adlc.core.models import Ticket
from adlc.db.intake_state import RUN_STARTED, IntakeState
from adlc.db.repos import get_or_create_org
from adlc.db.tables import Event
from adlc.fakes import FakeTracker
from adlc.graph.build import build_graph
from adlc.graph.lifecycle import start_tracked
from adlc.graph.recovery import recover
from adlc.graph.state import Deps
from adlc.serve import serve
from tests import conftest
from tests.conftest import Seed

SCENARIO = Path(__file__).parents[2] / "fixtures/scenarios/coverage-keyerror/scenario.json"


def ticket(key: str) -> Ticket:
    return Ticket(key=key, summary="crash", status="ready-for-agent")


def rca_comments(tracker: FakeTracker) -> list[tuple[str, str]]:
    return [c for c in tracker.comments if "root cause" in c[1]]


async def last_actions(session: AsyncSession, seed: Seed, key: str) -> list[str]:
    stmt = select(Event.action, Event.payload).where(Event.org_id == seed.org_a).order_by(Event.id)
    return [a for a, p in (await session.execute(stmt)).all() if p.get("ticket") == key]


def world(session: AsyncSession, seed: Seed, tracker: FakeTracker) -> tuple[Any, IntakeState]:
    """One graph that outlives a 'crash', like the Postgres checkpoints do in real life."""
    graph = build_graph(Deps(config=load_config(), llms={}, tracker=tracker), InMemorySaver())
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)  # type: ignore[arg-type]
    return graph, IntakeState(sessions, seed.org_a)


async def test_a_run_cut_off_mid_way_continues_and_posts_nothing_twice(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    tracker = FakeTracker(fail_label="adlc-rca-ready")  # post_rca comments, then dies on the label
    graph, state = world(session, seed, tracker)
    with pytest.raises(RuntimeError):
        await start_tracked(graph, state, ticket("BUG-8"))
    assert await state.busy_tickets() == ["BUG-8"]  # looks busy: the gap from step 3.3
    assert await state.active() == 1

    async def get_ticket(key: str) -> Ticket:
        return ticket(key)

    assert await recover(state, lambda key: graph, get_ticket) == [("BUG-8", "continue")]

    assert len(rca_comments(tracker)) == 1  # not posted twice
    assert ("BUG-8", "adlc-rca-ready") in tracker.labels
    assert await state.active() == 0  # the slot is free again
    assert await last_actions(session, seed, "BUG-8") == [
        "run.started",
        "run.resumed",
        "run.parked",
    ]


async def test_a_lost_parked_event_is_written_without_running_anything(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    tracker = FakeTracker()
    graph, state = world(session, seed, tracker)
    await start_tracked(graph, state, ticket("BUG-9"))  # parks at Gate 1
    comments_before = len(tracker.comments)
    await state.record_run("BUG-9", RUN_STARTED)  # as if the parked event never got written

    async def get_ticket(key: str) -> Ticket:
        return ticket(key)

    assert await recover(state, lambda key: graph, get_ticket) == [("BUG-9", "mark_parked")]
    assert len(tracker.comments) == comments_before
    assert await state.active() == 0


async def test_a_run_that_never_saved_a_checkpoint_is_started_again(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    tracker = FakeTracker()
    graph, state = world(session, seed, tracker)
    await state.record_run("BUG-10", RUN_STARTED)  # died right after this, before the graph ran

    async def get_ticket(key: str) -> Ticket:
        return ticket(key)

    assert await recover(state, lambda key: graph, get_ticket) == [("BUG-10", "restart")]
    assert await state.active() == 0
    assert len(rca_comments(tracker)) == 1


async def test_one_broken_run_does_not_stop_the_others(
    session: AsyncSession, seed: Seed, capsys: pytest.CaptureFixture[str]
) -> None:
    await session.commit()
    tracker = FakeTracker()
    graph, state = world(session, seed, tracker)
    await state.record_run("BAD-1", RUN_STARTED)
    await state.record_run("BUG-11", RUN_STARTED)

    def make_graph(key: str) -> Any:
        if key == "BAD-1":
            raise RuntimeError("cannot build")
        return graph

    async def get_ticket(key: str) -> Ticket:
        return ticket(key)

    assert await recover(state, make_graph, get_ticket) == [("BUG-11", "restart")]
    assert "recovery of BAD-1 failed" in capsys.readouterr().out
    assert await state.busy_tickets() == ["BAD-1"]  # still busy: tried again at the next start


# ---- the plan's check, through the real `adlc serve` ----


@pytest.fixture
def use_test_database(monkeypatch: pytest.MonkeyPatch, session: object) -> None:
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())


async def test_kill_during_a_run_then_serve_again_continues_with_no_duplicate_comments(
    use_test_database: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "tickets.json"
    cfg = load_config()
    tracker = FileTracker(path, cfg.tracker.ready_status, cfg.labels.intake)
    tracker.seed(scenario_tickets(SCENARIO))

    original = FileTracker.add_label
    died = []

    async def dies_once(self: FileTracker, key: str, label: str) -> None:
        if label == "adlc-rca-ready" and not died:  # the process "dies" after the RCA comment
            died.append(True)
            raise RuntimeError("process died")
        await original(self, key, label)

    monkeypatch.setattr(FileTracker, "add_label", dies_once)

    url = conftest.test_database_url()
    await serve(url, path, interval=0, max_polls=1)  # first runner: dies mid-run
    assert "poll failed" in capsys.readouterr().out

    await serve(url, path, interval=0, max_polls=1)  # second runner: recovers at start
    assert "recovered SCRUM-101: continue" in capsys.readouterr().out

    assert len([c for c in tracker.comments("SCRUM-101") if "root cause" in c]) == 1
    assert len([c for c in tracker.comments("SCRUM-101") if "picked" in c]) == 1
    assert await run_cli(["status", "SCRUM-101"]) == 0
    assert "gate 'rca'" in capsys.readouterr().out
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as s:
        org = await get_or_create_org(s, "local", "Local")
        await s.commit()
    assert await IntakeState(sessions, org.id).active() == 0
    await engine.dispose()
