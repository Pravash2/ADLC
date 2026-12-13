import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from adlc.core.enums import ActorType, ArtifactKind, Decision, Gate, WorkItemStatus
from adlc.db import repos
from adlc.db.tables import Artifact, WorkItem
from tests.conftest import Seed


async def test_cancel_keeps_the_row_and_sets_the_status(session: AsyncSession, seed: Seed) -> None:
    item = await repos.cancel_work_item(session, seed.org_a, seed.work_item_a)
    assert item is not None
    assert item.status == WorkItemStatus.cancelled
    again = await session.get(WorkItem, seed.work_item_a)  # the row is still there
    assert again is not None
    assert again.status == WorkItemStatus.cancelled


async def test_cancel_in_another_org_does_nothing(session: AsyncSession, seed: Seed) -> None:
    assert await repos.cancel_work_item(session, seed.org_b, seed.work_item_a) is None
    item = await repos.get_work_item(session, seed.org_a, seed.work_item_a)
    assert item is not None
    assert item.status == WorkItemStatus.queued


async def test_cancel_unknown_id_returns_none(session: AsyncSession, seed: Seed) -> None:
    assert await repos.cancel_work_item(session, seed.org_a, uuid.uuid4()) is None


async def test_events_are_added_in_order_and_default_to_an_empty_payload(
    session: AsyncSession, seed: Seed
) -> None:
    for action in ("claimed", "triaged"):
        await repos.add_event(
            session, seed.org_a, actor_type=ActorType.system, action=action, source="test",
            work_item_id=seed.work_item_a,
        )  # fmt: skip
    events = await repos.list_events(session, seed.org_a, seed.work_item_a)
    assert [e.action for e in events] == ["claimed", "triaged"]
    assert events[0].payload == {}


async def test_events_of_another_org_are_invisible(session: AsyncSession, seed: Seed) -> None:
    await repos.add_event(
        session, seed.org_a, actor_type=ActorType.system, action="claimed", source="test",
        work_item_id=seed.work_item_a,
    )  # fmt: skip
    assert await repos.list_events(session, seed.org_b, seed.work_item_a) == []


async def test_get_artifact_only_inside_its_org(session: AsyncSession, seed: Seed) -> None:
    artifact = Artifact(
        org_id=seed.org_a, run_id=seed.run_a, work_item_id=seed.work_item_a,
        kind=ArtifactKind.rca, data={"summary": "x"},
    )  # fmt: skip
    session.add(artifact)
    await session.flush()
    found = await repos.get_artifact(session, seed.org_a, artifact.id)
    assert found is not None
    assert found.id == artifact.id
    assert await repos.get_artifact(session, seed.org_b, artifact.id) is None


async def test_one_approval_per_run_and_gate(session: AsyncSession, seed: Seed) -> None:
    def approve(gate: Gate) -> object:
        return repos.add_approval(
            session, seed.org_a, work_item_id=seed.work_item_a, run_id=seed.run_a,
            gate=gate, decision=Decision.approved, decided_by=seed.user_a,
        )  # fmt: skip

    await approve(Gate.rca)
    with pytest.raises(repos.DuplicateApproval):
        await approve(Gate.rca)
    await approve(Gate.merge)  # a different gate is fine, and the session still works
