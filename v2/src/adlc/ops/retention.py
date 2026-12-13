"""The daily clean-up. (step 9.4)

    graph checkpoints   30 days after the run ended
    artifacts           90 days (evidence, diffs, logs, transcripts)
    sandbox leftovers   boxes and volumes older than any run may live
    memory, events, approvals: kept

Langfuse traces live in its own database: see infra/langfuse/README.md for their 30 days.
"""

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.enums import RunStatus
from adlc.db.tables import Approval, Artifact, Run, WorkItem
from adlc.sandbox.docker import LABEL, SandboxError, docker

CHECKPOINT_DAYS = 30
ARTIFACT_DAYS = 90
ORPHAN_AGE = timedelta(hours=2)  # no box lives longer than 25 minutes
OPEN = (RunStatus.queued, RunStatus.running)

Docker = Callable[..., bytes]


@dataclass(frozen=True)
class Cleaned:
    checkpoints: int = 0
    artifacts: int = 0
    containers: int = 0
    volumes: int = 0


async def prune_checkpoints(
    sessions: async_sessionmaker[AsyncSession], org_id: uuid.UUID, saver: Any, now: datetime
) -> int:
    """Delete the saved graph of every ticket whose newest run ended long enough ago."""
    cutoff = now - timedelta(days=CHECKPOINT_DAYS)
    async with sessions() as session:
        stmt = (
            select(WorkItem.external_key, Run.status, Run.ended_at)
            .join(Run, Run.work_item_id == WorkItem.id)
            .where(WorkItem.org_id == org_id, Run.org_id == org_id)
            .order_by(Run.attempt)
        )
        latest = {key: (status, ended) for key, status, ended in (await session.execute(stmt))}
    done = 0
    for key, (status, ended) in latest.items():
        if status in OPEN or ended is None or ended > cutoff:
            continue
        if await saver.aget_tuple({"configurable": {"thread_id": key}}) is None:
            continue  # pruned on an earlier day
        await saver.adelete_thread(key)
        done += 1
    return done


async def prune_artifacts(
    sessions: async_sessionmaker[AsyncSession], org_id: uuid.UUID, now: datetime
) -> int:
    cutoff = now - timedelta(days=ARTIFACT_DAYS)
    async with sessions() as session:
        open_runs = select(Run.id).where(Run.org_id == org_id, Run.status.in_(OPEN))
        approved = select(Approval.artifact_id).where(
            Approval.org_id == org_id, Approval.artifact_id.is_not(None)
        )
        stmt = (
            delete(Artifact)
            .where(
                Artifact.org_id == org_id,
                Artifact.created_at < cutoff,
                Artifact.run_id.not_in(open_runs),
                Artifact.id.not_in(approved),  # what a person signed off on stays
            )
            .returning(Artifact.id)
        )
        count = len((await session.execute(stmt)).all())
        await session.commit()
    return count


def older_than(run: Docker, kind: tuple[str, ...], names: list[str], field: str,
               cutoff: datetime) -> list[str]:  # fmt: skip
    old = []
    for name in names:
        try:
            created = run(*kind, "inspect", "--format", "{{." + field + "}}", name)
        except SandboxError:
            continue  # it went away by itself
        if datetime.fromisoformat(created.decode().strip()) < cutoff:
            old.append(name)
    return old


def find_orphans(now: datetime, run: Docker = docker) -> tuple[list[str], list[str]]:
    """(containers, volumes) with our label that are older than any run can be."""
    cutoff = now - ORPHAN_AGE
    boxes = run("ps", "-a", "--filter", f"label={LABEL}", "--format", "{{.Names}}").decode()
    volumes = run("volume", "ls", "--filter", f"label={LABEL}", "--format", "{{.Name}}").decode()
    return (
        older_than(run, ("container",), boxes.split(), "Created", cutoff),
        older_than(run, ("volume",), volumes.split(), "CreatedAt", cutoff),
    )


def sweep_orphans(now: datetime, run: Docker = docker) -> tuple[int, int]:
    containers, volumes = find_orphans(now, run)
    for name in containers:  # containers first: a volume in use cannot be removed
        run("rm", "-f", name)
    for name in volumes:
        run("volume", "rm", "-f", name)
    return len(containers), len(volumes)


async def clean_up(
    sessions: async_sessionmaker[AsyncSession],
    org_id: uuid.UUID,
    saver: Any,
    now: datetime | None = None,
    run: Docker = docker,
) -> Cleaned:
    now = now or datetime.now(UTC)
    checkpoints = await prune_checkpoints(sessions, org_id, saver, now)
    artifacts = await prune_artifacts(sessions, org_id, now)
    try:
        containers, volumes = await asyncio.to_thread(sweep_orphans, now, run)
    except (SandboxError, OSError):  # no Docker on this machine: nothing to sweep
        containers, volumes = 0, 0
    return Cleaned(checkpoints, artifacts, containers, volumes)
