"""Repositories: the only place that talks to the tables.

Rules: every query filters by org_id. Work items are cancelled, never deleted.
Events are only ever added. Functions flush but never commit: the caller owns the transaction.
"""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from adlc.core.enums import (
    ActorType,
    ArtifactKind,
    Decision,
    Gate,
    Role,
    RunStatus,
    Stage,
    WorkItemStatus,
)
from adlc.db.tables import Agent, Approval, Artifact, Event, Org, Run, User, WorkItem


class DuplicateApproval(Exception):
    """This run already has a decision for this gate."""


async def get_work_item(
    session: AsyncSession, org_id: uuid.UUID, work_item_id: uuid.UUID
) -> WorkItem | None:
    stmt = select(WorkItem).where(WorkItem.id == work_item_id, WorkItem.org_id == org_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_events(
    session: AsyncSession, org_id: uuid.UUID, work_item_id: uuid.UUID
) -> list[Event]:
    stmt = (
        select(Event)
        .where(Event.org_id == org_id, Event.work_item_id == work_item_id)
        .order_by(Event.id)
    )
    return list((await session.execute(stmt)).scalars())


async def cancel_work_item(
    session: AsyncSession, org_id: uuid.UUID, work_item_id: uuid.UUID
) -> WorkItem | None:
    """Set status to cancelled and return the item. None if it is not in this org."""

    item = await get_work_item(session, org_id, work_item_id)
    if item is not None:
        item.status = WorkItemStatus.cancelled
        await session.flush()
    return item


async def add_event(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    actor_type: ActorType,
    action: str,
    source: str,
    work_item_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    actor_id: str | None = None,
    dedupe_key: str | None = None,
    payload: dict[str, Any] | None = None,
) -> Event:
    """Append one event. There is deliberately no update or delete function for events."""

    event = Event(
        org_id=org_id,
        work_item_id=work_item_id,
        run_id=run_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        dedupe_key=dedupe_key,
        source=source,
        payload=payload or {},
    )
    session.add(event)
    await session.flush()
    return event


async def event_exists(session: AsyncSession, org_id: uuid.UUID, dedupe_key: str) -> bool:
    """Has an event with this dedupe_key already been written for this org?"""
    # TODO(pravash): select one Event id where org_id and dedupe_key match, and say whether
    #   a row came back.
    #   — hint: select(Event.id).where(...).limit(1), then .first() is not None
    stmt = select(Event.id).where(Event.org_id == org_id, Event.dedupe_key == dedupe_key).limit(1)
    return (await session.execute(stmt)).first() is not None


async def get_or_create_org(session: AsyncSession, slug: str, name: str) -> Org:
    """Local mode has one organisation. Find it by slug, or make it. (orgs has no org_id.)"""
    org = (await session.execute(select(Org).where(Org.slug == slug))).scalar_one_or_none()
    if org is None:
        org = Org(name=name, slug=slug)
        session.add(org)
        await session.flush()
    return org


async def get_artifact(
    session: AsyncSession, org_id: uuid.UUID, artifact_id: uuid.UUID
) -> Artifact | None:
    """One artifact by id, only if it belongs to this org."""

    stmt = select(Artifact).where(Artifact.id == artifact_id, Artifact.org_id == org_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def add_approval(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    work_item_id: uuid.UUID,
    run_id: uuid.UUID,
    gate: Gate,
    decision: Decision,
    decided_by: uuid.UUID,
    artifact_id: uuid.UUID | None = None,
    comment: str | None = None,
) -> Approval:
    """Record one decision. A second decision for the same run and gate raises DuplicateApproval."""

    approval = Approval(
        org_id=org_id,
        work_item_id=work_item_id,
        run_id=run_id,
        artifact_id=artifact_id,
        gate=gate,
        decision=decision,
        comment=comment,
        decided_by=decided_by,
    )
    try:
        async with session.begin_nested():
            session.add(approval)
            await session.flush()
    except IntegrityError:
        raise DuplicateApproval(f"run {run_id} already has a decision for gate {gate}") from None
    return approval


HARNESS_AGENT = "bug-harness"


async def get_or_create_work_item(
    session: AsyncSession, org_id: uuid.UUID, *, source: str, key: str, title: str, repo: str
) -> WorkItem:
    """The work item of a ticket. Made once: (org, source, key) is unique."""
    stmt = select(WorkItem).where(
        WorkItem.org_id == org_id, WorkItem.source == source, WorkItem.external_key == key
    )
    item = (await session.execute(stmt)).scalar_one_or_none()
    if item is None:
        item = WorkItem(
            org_id=org_id,
            source=source,
            external_key=key,
            title=title[:255],
            repo=repo,
            stage=Stage.fix,
            status=WorkItemStatus.running,
        )
        session.add(item)
        await session.flush()
    return item


async def get_or_create_agent(session: AsyncSession, org_id: uuid.UUID, model: str) -> Agent:
    """The one agent row every run of the harness points at (prompts live in code for now)."""
    stmt = select(Agent).where(Agent.org_id == org_id, Agent.name == HARNESS_AGENT)
    agent = (await session.execute(stmt.order_by(Agent.version.desc()))).scalars().first()
    if agent is None:
        agent = Agent(
            org_id=org_id,
            stage=Stage.fix,
            name=HARNESS_AGENT,
            version=1,
            model=model,
            system_prompt="(the prompts live in the code; see graph/triage.py)",
            max_steps=25,
            cost_limit_usd=2,
        )
        session.add(agent)
        await session.flush()
    return agent


async def get_or_create_approver(session: AsyncSession, org_id: uuid.UUID, name: str) -> User:
    """The user row for the person who decided. The CLI knows only a name, so until real
    sign-in exists the email is the name at a domain that can never receive mail."""
    local = "-".join(name.lower().split()) or "unknown"
    email = local if "@" in local else f"{local}@local.invalid"
    stmt = select(User).where(User.org_id == org_id, func.lower(User.email) == email)
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None:
        user = User(org_id=org_id, email=email, name=name or "unknown", role=Role.approver)
        session.add(user)
        await session.flush()
    return user


async def latest_run(
    session: AsyncSession, org_id: uuid.UUID, work_item_id: uuid.UUID
) -> Run | None:
    stmt = (
        select(Run)
        .where(Run.org_id == org_id, Run.work_item_id == work_item_id, Run.stage == Stage.fix)
        .order_by(Run.attempt.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def run_for_ticket(
    session: AsyncSession, org_id: uuid.UUID, *, source: str, key: str
) -> tuple[WorkItem, Run]:
    """The work item and the latest run of a ticket. LookupError if start() never ran."""
    item_stmt = select(WorkItem).where(
        WorkItem.org_id == org_id, WorkItem.source == source, WorkItem.external_key == key
    )
    item = (await session.execute(item_stmt)).scalar_one_or_none()
    run = await latest_run(session, org_id, item.id) if item else None
    if item is None or run is None:
        raise LookupError(f"no run for {key}: start() was not called")
    return item, run


async def add_artifact(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    run: Run,
    kind: ArtifactKind,
    data: dict[str, Any],
) -> Artifact:
    """Save a blob. The version counts up per (run, kind): 1, 2, 3 ..."""
    top = select(func.coalesce(func.max(Artifact.version), 0)).where(
        Artifact.org_id == org_id, Artifact.run_id == run.id, Artifact.kind == kind
    )
    version = (await session.execute(top)).scalar_one() + 1
    artifact = Artifact(
        org_id=org_id,
        run_id=run.id,
        work_item_id=run.work_item_id,
        kind=kind,
        version=version,
        data=data,
    )
    session.add(artifact)
    await session.flush()
    return artifact


def is_open(run: Run) -> bool:
    return run.status in (RunStatus.queued, RunStatus.running)


async def find_active_ticket(
    session: AsyncSession, org_id: uuid.UUID, *, source: str, signature: str, exclude: str
) -> str | None:
    """The oldest other ticket whose run is still going and whose evidence event carries the
    error signature. Runs parked at a gate are still `running`, so they count."""
    stmt = (
        select(WorkItem.external_key)
        .join(Run, Run.work_item_id == WorkItem.id)
        .join(Event, Event.run_id == Run.id)
        .where(
            Event.org_id == org_id,
            WorkItem.source == source,
            WorkItem.external_key != exclude,
            Run.status == RunStatus.running,
            Event.action == "node.evidence",
            Event.payload["signature"].as_string() == signature,
        )
        .order_by(Event.id)
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()
