"""Clean-up and health against the real test database, with a pretend Docker and a fake clock."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import NullPool, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from adlc.core.config import load_config
from adlc.core.enums import ArtifactKind, RunStatus
from adlc.db.intake_state import RUN_PARKED, RUN_STARTED, IntakeState
from adlc.db.lock import runner_lock
from adlc.db.tables import Artifact, Run
from adlc.memory import open_memory
from adlc.ops.health import Alerter, Problem, check_health, webhook_sender
from adlc.ops.retention import clean_up, find_orphans
from adlc.sandbox.docker import SandboxError
from tests.conftest import Seed, test_database_url

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


class FakeDocker:
    def __init__(self, boxes: dict[str, int], volumes: dict[str, int]) -> None:
        """name -> age in hours"""
        self.boxes, self.volumes = boxes, volumes
        self.removed: list[str] = []

    def __call__(self, *args: str) -> bytes:
        if args[0] == "ps":
            return "\n".join(self.boxes).encode()
        if args[:2] == ("volume", "ls"):
            return "\n".join(self.volumes).encode()
        if args[1] == "inspect":
            ages = self.boxes if args[0] == "container" else self.volumes
            return (NOW - timedelta(hours=ages[args[-1]])).isoformat().encode()
        self.removed.append(args[-1])
        return b""


def sessions() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(test_database_url(), poolclass=NullPool)
    return async_sessionmaker(engine, expire_on_commit=False)


async def make_run(session: AsyncSession, seed: Seed, status: RunStatus, days_ago: int) -> None:
    run = await session.get(Run, seed.run_a)
    assert run is not None
    run.status = status
    run.ended_at = None if status is RunStatus.running else NOW - timedelta(days=days_ago)
    session.add(
        Artifact(
            org_id=seed.org_a,
            run_id=seed.run_a,
            work_item_id=seed.work_item_a,
            kind=ArtifactKind.diff,
            data={"x": 1},
            created_at=NOW - timedelta(days=days_ago),
        )
    )
    await session.commit()


async def thread_saver() -> Any:
    saver = InMemorySaver()
    config: Any = {"configurable": {"thread_id": "MOB-1", "checkpoint_ns": ""}}
    from langgraph.checkpoint.base import empty_checkpoint

    saver.put(config, empty_checkpoint(), {}, {})
    return saver


async def artifacts(session: AsyncSession) -> int:
    return len((await session.execute(select(Artifact.id))).all())


async def test_only_what_is_past_its_window_goes(session: AsyncSession, seed: Seed) -> None:
    for days, checkpoints, left in [(29, 0, 1), (31, 1, 2), (91, 1, 2)]:
        await make_run(session, seed, RunStatus.succeeded, days)
        saver = await thread_saver()
        done = await clean_up(sessions(), seed.org_a, saver, NOW, FakeDocker({}, {}))
        assert done.checkpoints == checkpoints, days
        assert await artifacts(session) == left, days  # the 91-day one is the only one deleted


async def test_a_run_still_going_loses_nothing(session: AsyncSession, seed: Seed) -> None:
    await make_run(session, seed, RunStatus.running, 200)
    done = await clean_up(sessions(), seed.org_a, await thread_saver(), NOW, FakeDocker({}, {}))
    assert (done.checkpoints, done.artifacts) == (0, 0)


async def test_another_orgs_rows_are_not_touched(session: AsyncSession, seed: Seed) -> None:
    await make_run(session, seed, RunStatus.succeeded, 200)
    done = await clean_up(sessions(), seed.org_b, await thread_saver(), NOW, FakeDocker({}, {}))
    assert (done.checkpoints, done.artifacts) == (0, 0)


def test_only_old_boxes_are_orphans() -> None:
    docker = FakeDocker({"old": 5, "new": 1}, {"old-v": 3, "new-v": 0})
    assert find_orphans(NOW, docker) == (["old"], ["old-v"])


async def health(seed: Seed, docker: Any = None, now: datetime | None = None) -> list[str]:
    found = await check_health(
        sessions(), seed.org_a, load_config(), now, docker or FakeDocker({}, {})
    )
    return [p.code for p in found]


async def test_runner_down_and_up(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    assert await health(seed) == ["runner_down"]
    engine = create_async_engine(test_database_url(), poolclass=NullPool)
    async with runner_lock(engine):
        assert await health(seed) == []


async def test_stuck_run_day_cap_orphans_and_no_docker(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    state = IntakeState(sessions(), seed.org_a)
    await state.record_run("MOB-1", RUN_STARTED)
    await state.record_cost("MOB-1", Decimal("25.00"))
    later = datetime.now(UTC) + timedelta(hours=1)
    assert "stuck:MOB-1" not in await health(seed)
    codes = await health(seed, FakeDocker({"old": 9999}, {}), later)
    assert "stuck:MOB-1" in codes and "orphans" in codes
    assert "day_cap" in await health(seed)

    def broken(*args: str) -> bytes:
        raise SandboxError("no daemon")

    assert "docker_down" in await health(seed, broken)
    await state.record_run("MOB-1", RUN_PARKED)  # waiting for a person is not stuck
    assert "stuck:MOB-1" not in await health(seed, now=later)


async def test_one_alert_per_problem_not_one_per_check() -> None:
    sent: list[str] = []
    fail = [True]

    def handle(request: httpx.Request) -> httpx.Response:
        if fail and fail.pop():
            return httpx.Response(500)
        sent.append(request.content.decode())
        return httpx.Response(200)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    alerter = Alerter(webhook_sender("https://hooks.example/x", client))
    down = [Problem("runner_down", "The runner is not running.")]
    assert await alerter.report(down) == []  # the webhook failed: try again
    assert await alerter.report(down) == ["runner_down"]
    assert await alerter.report(down) == []
    await alerter.report([])  # it recovered
    assert await alerter.report(down) == ["runner_down"]
    assert len(sent) == 2 and "ADLC: The runner" in sent[0]


async def test_memory_in_real_postgres() -> None:
    async with open_memory(test_database_url(), "org-test") as memory:
        for entry in await memory.entries("svc"):
            await memory.forget("svc", entry[1])
        await memory.add_note("svc", "n1", "hello")
        assert await memory.notes("svc") == ["hello"]
        from tests.unit.test_memory import rca

        await memory.remember("svc", "BUG-1", "sig", rca())
        assert [f["ticket"] for f in await memory.similar("svc", "sig")] == ["BUG-1"]
        assert await memory.similar("svc", "other") == []
        await memory.forget("svc", "n1")
        await memory.forget("svc", "BUG-1")


async def test_a_ticket_waiting_at_a_gate_is_announced(session: AsyncSession, seed: Seed) -> None:
    from adlc.core.enums import WorkItemStatus
    from adlc.db.tables import WorkItem
    from adlc.ops.health import waiting_for_people

    item = await session.get(WorkItem, seed.work_item_a)
    assert item is not None
    item.status = WorkItemStatus.waiting_approval
    await session.commit()
    engine = create_async_engine(test_database_url(), poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    found = await waiting_for_people(sessions, seed.org_a)
    assert [p.code for p in found] == ["waiting:MOB-1"]
    assert "waiting for your decision: Crash" in found[0].message
    assert await waiting_for_people(sessions, seed.org_b) == []  # other org
    await engine.dispose()
