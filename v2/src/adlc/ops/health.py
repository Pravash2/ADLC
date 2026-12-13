"""Is the harness healthy, and tell one place when it is not. (step 9.5)

`adlc monitor` runs this every 5 minutes in its own process, so it can notice that the runner
is gone. A problem is announced once, and again only if it went away and came back.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.config import AdlcConfig
from adlc.core.enums import WorkItemStatus
from adlc.db.intake_state import BUSY, RUN_ACTIONS, IntakeState
from adlc.db.lock import RUNNER_LOCK_KEY
from adlc.db.tables import Event, Run, WorkItem
from adlc.ops.retention import Docker, find_orphans
from adlc.sandbox.docker import SandboxError, docker

CHECK_SECONDS = 300
MARGIN_MINUTES = 10  # past a stage's own time limit before a run counts as stuck


@dataclass(frozen=True)
class Problem:
    code: str  # stable, so the same problem is not announced twice
    message: str


async def runner_alive(sessions: async_sessionmaker[AsyncSession]) -> bool:
    """The runner holds a Postgres advisory lock for as long as it lives."""
    query = text(
        "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted "
        "AND objid = :key AND database = "
        "(SELECT oid FROM pg_database WHERE datname = current_database())"
    )
    async with sessions() as session:
        return bool((await session.execute(query, {"key": RUNNER_LOCK_KEY})).scalar_one())


async def stuck_runs(
    sessions: async_sessionmaker[AsyncSession],
    org_id: uuid.UUID,
    config: AdlcConfig,
    now: datetime,
) -> list[str]:
    """Busy runs where nothing has been written for longer than any one step may take."""
    limit = timedelta(minutes=max(config.caps.rca_minutes, config.caps.fix_minutes))
    limit += timedelta(minutes=MARGIN_MINUTES)
    async with sessions() as session:
        runs = (
            select(Event.action, Event.payload, Event.created_at)
            .where(Event.org_id == org_id, Event.action.in_(RUN_ACTIONS))
            .order_by(Event.id)
        )
        latest = {p["ticket"]: (a, when) for a, p, when in (await session.execute(runs))}
        stuck = []
        for key, (action, since) in latest.items():
            if action not in BUSY:
                continue
            node = (
                select(Event.created_at)
                .join(Run, Run.id == Event.run_id)
                .join(WorkItem, WorkItem.id == Run.work_item_id)
                .where(Event.org_id == org_id, WorkItem.external_key == key)
                .order_by(Event.id.desc())
                .limit(1)
            )
            last_node = (await session.execute(node)).scalar_one_or_none()
            if now - max(since, last_node or since) > limit:
                stuck.append(key)
    return stuck


async def check_health(
    sessions: async_sessionmaker[AsyncSession],
    org_id: uuid.UUID,
    config: AdlcConfig,
    now: datetime | None = None,
    run: Docker = docker,
) -> list[Problem]:
    now = now or datetime.now(UTC)
    problems = []
    if not await runner_alive(sessions):
        problems.append(Problem("runner_down", "The runner (adlc serve) is not running."))
    for key in await stuck_runs(sessions, org_id, config, now):
        problems.append(Problem(f"stuck:{key}", f"{key} has made no progress for too long."))
    spent = await IntakeState(sessions, org_id).spent_today()
    if spent >= config.caps.day_usd:
        problems.append(Problem("day_cap", f"The day cap of ${config.caps.day_usd} is used up."))
    try:
        boxes, volumes = await asyncio.to_thread(find_orphans, now, run)
        if boxes or volumes:
            message = f"{len(boxes)} old sandbox boxes and {len(volumes)} volumes are left over."
            problems.append(Problem("orphans", message))
    except (SandboxError, OSError):
        problems.append(Problem("docker_down", "Docker does not answer, so no fix can run."))
    return problems


async def waiting_for_people(
    sessions: async_sessionmaker[AsyncSession], org_id: uuid.UUID
) -> list[Problem]:
    """Tickets parked at a gate. Not a fault, but someone has to decide, so it is announced."""
    async with sessions() as session:
        stmt = select(WorkItem.external_key, WorkItem.title).where(
            WorkItem.org_id == org_id, WorkItem.status == WorkItemStatus.waiting_approval
        )
        rows = (await session.execute(stmt)).all()
    return [
        Problem(f"waiting:{key}", f"{key} is waiting for your decision: {title}")
        for key, title in rows
    ]


def webhook_sender(url: str, client: httpx.AsyncClient) -> Callable[[str], Awaitable[None]]:
    """A Teams or Slack incoming webhook: both accept {"text": ...}."""

    async def send(message: str) -> None:
        response = await client.post(url, json={"text": message})
        if response.status_code >= 300:
            raise RuntimeError(f"the alert webhook said {response.status_code}")

    return send


@dataclass
class Alerter:
    send: Callable[[str], Awaitable[None]]
    announced: set[str] = field(default_factory=set)

    async def report(self, problems: list[Problem]) -> list[str]:
        """Send what is new. Returns the codes sent. A failed send is tried again next time."""
        now = {p.code for p in problems}
        self.announced &= now  # what cleared may be announced again later
        sent = []
        for problem in problems:
            if problem.code in self.announced:
                continue
            try:
                await self.send(f"ADLC: {problem.message}")
            except Exception as error:  # noqa: BLE001  the monitor must keep running
                print(f"alert not sent: {type(error).__name__}")
                continue
            self.announced.add(problem.code)
            sent.append(problem.code)
        return sent
