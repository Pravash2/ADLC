"""What the Postgres recorder leaves in the tables."""

import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.enums import ArtifactKind, RunStatus, WorkItemStatus
from adlc.db.recorder import PostgresRecorder
from adlc.db.tables import Artifact, Event, Run, WorkItem
from adlc.graph.build import build_graph
from tests.conftest import Seed
from tests.world import make_deps, ticket

THREAD: Any = {"configurable": {"thread_id": "T-1"}}


def make(session: AsyncSession, org: uuid.UUID) -> PostgresRecorder:
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)  # type: ignore[arg-type]
    return PostgresRecorder(sessions, org)


async def item_and_runs(session: AsyncSession, key: str) -> tuple[WorkItem, list[Run]]:
    item = (
        await session.execute(select(WorkItem).where(WorkItem.external_key == key))
    ).scalar_one()
    runs = (
        await session.execute(select(Run).where(Run.work_item_id == item.id).order_by(Run.attempt))
    ).scalars()
    return item, list(runs)


async def test_start_makes_one_work_item_one_run_and_one_agent(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    rec = make(session, seed.org_a)
    await rec.start("BUG-1", "Crash on launch", "your-org/mobile-app", "model-x")
    await rec.start("BUG-1", "Crash on launch", "your-org/mobile-app", "model-x")
    session.expire_all()
    item, runs = await item_and_runs(session, "BUG-1")
    assert (item.title, item.repo, item.status) == (
        "Crash on launch",
        "your-org/mobile-app",
        WorkItemStatus.running,
    )
    assert [(r.attempt, r.status, r.model) for r in runs] == [(1, RunStatus.running, "model-x")]


async def test_a_second_run_after_finish_is_attempt_two(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    rec = make(session, seed.org_a)
    await rec.start("BUG-1", "t", "r", "m")
    await rec.finish("BUG-1", "merged")
    await rec.start("BUG-1", "t", "r", "m")
    session.expire_all()
    _, runs = await item_and_runs(session, "BUG-1")
    assert [(r.attempt, r.status) for r in runs] == [
        (1, RunStatus.succeeded),
        (2, RunStatus.running),
    ]


@pytest.mark.parametrize(
    ("outcome", "run_status", "item_status"),
    [
        ("merged", RunStatus.succeeded, WorkItemStatus.done),
        ("needs_info", RunStatus.succeeded, WorkItemStatus.done),
        ("triage_failed", RunStatus.failed, WorkItemStatus.failed),
        ("budget", RunStatus.stopped_limit, WorkItemStatus.failed),
    ],
)
async def test_finish_sets_the_statuses_and_the_end_time(
    outcome: str,
    run_status: RunStatus,
    item_status: WorkItemStatus,
    session: AsyncSession,
    seed: Seed,
) -> None:
    await session.commit()
    rec = make(session, seed.org_a)
    await rec.start("BUG-1", "t", "r", "m")
    await rec.finish("BUG-1", outcome)
    session.expire_all()
    item, [run] = await item_and_runs(session, "BUG-1")
    assert (run.status, item.status) == (run_status, item_status)
    assert run.ended_at is not None


async def test_an_event_row_is_tied_to_the_work_item_and_the_run(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    rec = make(session, seed.org_a)
    await rec.start("BUG-1", "t", "r", "m")
    await rec.event("BUG-1", "triage", {"seconds": 0.5})
    session.expire_all()
    item, [run] = await item_and_runs(session, "BUG-1")
    row = (await session.execute(select(Event).where(Event.action == "node.triage"))).scalar_one()
    assert (row.work_item_id, row.run_id, row.source) == (item.id, run.id, "graph")
    assert row.payload == {"seconds": 0.5}


async def test_costs_and_tokens_add_up_on_the_run_and_the_work_item(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    rec = make(session, seed.org_a)
    await rec.start("BUG-1", "t", "r", "m")
    await rec.event("BUG-1", "triage", {"usd": "0.00012", "input_tokens": 900, "output_tokens": 60})
    await rec.event(
        "BUG-1", "root_cause", {"usd": "0.30", "input_tokens": 5000, "output_tokens": 800}
    )
    await rec.event("BUG-1", "claim", {"seconds": 0.1})  # no cost
    session.expire_all()
    item, [run] = await item_and_runs(session, "BUG-1")
    assert run.cost_usd == Decimal("0.300120") == item.total_cost_usd
    assert (run.input_tokens, run.output_tokens) == (5900, 860)


async def test_artifact_versions_count_up_per_kind(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    rec = make(session, seed.org_a)
    await rec.start("BUG-1", "t", "r", "m")
    for _ in range(2):
        await rec.artifact("BUG-1", ArtifactKind.rca, {"v": 1})
    await rec.artifact("BUG-1", ArtifactKind.diff, {"v": 1})
    session.expire_all()
    rows = (
        await session.execute(
            select(Artifact.kind, Artifact.version).order_by(Artifact.created_at, Artifact.version)
        )
    ).all()
    assert sorted(rows) == [(ArtifactKind.diff, 1), (ArtifactKind.rca, 1), (ArtifactKind.rca, 2)]


async def test_another_org_cannot_read_an_artifact(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    mine, theirs = make(session, seed.org_a), make(session, seed.org_b)
    await mine.start("BUG-1", "t", "r", "m")
    saved = await mine.artifact("BUG-1", ArtifactKind.rca, {"secret": "x"})
    with pytest.raises(LookupError):
        await theirs.load(saved)


# --- a whole run, into the real tables -----------------------------------------------------------


async def test_a_full_mock_run_leaves_one_event_per_node_and_a_small_state(
    session: AsyncSession, seed: Seed, tmp_path: Path
) -> None:
    await session.commit()
    rec = make(session, seed.org_a)
    deps = make_deps(tmp_path, rec)
    app = build_graph(deps, InMemorySaver())

    await app.ainvoke({"ticket": ticket()}, THREAD)
    state = dict(app.get_state(THREAD).values)
    assert [n for n, _ in await rec.events("SCRUM-101")] == [
        "claim", "triage", "evidence", "root_cause", "post_rca",
    ]  # fmt: skip
    assert len(str(state)) < 3_000  # the pack is in the artifacts table, not in here

    await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), THREAD)
    await app.ainvoke(Command(resume={"merged": True}), THREAD)
    nodes = [n for n, _ in await rec.events("SCRUM-101")]
    assert nodes == [
        "claim", "triage", "evidence", "root_cause", "post_rca", "gate_rca",
        "drift_check", "fix", "validate", "open_pr", "gate_merge",
    ]  # fmt: skip  # each gate wrote ONE event although it ran twice

    session.expire_all()
    item, [run] = await item_and_runs(session, "SCRUM-101")
    assert (run.status, item.status) == (RunStatus.succeeded, WorkItemStatus.done)
    assert run.cost_usd == Decimal("0.00012")  # the triage call, the only model call so far
    assert run.input_tokens == 900

    triage = dict(await rec.events("SCRUM-101"))["triage"]
    assert triage["model"] == "claude-haiku-5-5" and triage["usd"] == "0.00012"
    pack = (
        await session.execute(select(Artifact).where(Artifact.kind == ArtifactKind.evidence_pack))
    ).scalar_one()
    assert pack.data is not None and len(pack.data["event"]["frames"]) == 2
    assert str(pack.id) == state["evidence_ref"]
    assert "example.com" not in str(pack.data)


async def test_a_handed_back_run_is_closed_by_the_exit_node(
    session: AsyncSession, seed: Seed, tmp_path: Path
) -> None:
    await session.commit()
    rec = make(session, seed.org_a)
    app = build_graph(make_deps(tmp_path, rec), InMemorySaver())
    await app.ainvoke({"ticket": ticket(error_id=None)}, THREAD)  # no error id: needs_info
    assert [n for n, _ in await rec.events("SCRUM-101")][-1] == "exit"
    session.expire_all()
    _, [run] = await item_and_runs(session, "SCRUM-101")
    assert run.status is RunStatus.succeeded


async def test_a_duplicate_is_only_looked_for_inside_the_same_org(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    mine, theirs = make(session, seed.org_a), make(session, seed.org_b)
    await mine.start("BUG-1", "t", "r", "m")
    await mine.event("BUG-1", "evidence", {"signature": "svc:sentry:1"})
    assert await theirs.find_active("svc:sentry:1", "BUG-9") is None
