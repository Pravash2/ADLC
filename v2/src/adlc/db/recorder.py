"""The logbook and the cargo hold in Postgres (see ports.Recorder).

Every call opens its own short session and commits, like the effect log, so a line is on disk
as soon as the call returns. Events are only ever added. Artifacts are redacted before they are
written: the raw text is never stored.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.enums import ActorType, ArtifactKind, Decision, Gate, RunStatus
from adlc.core.outcome import run_status_for, work_item_status_for
from adlc.db.repos import (
    DuplicateApproval,
    add_approval,
    add_artifact,
    add_event,
    find_active_ticket,
    get_artifact,
    get_or_create_agent,
    get_or_create_approver,
    get_or_create_work_item,
    is_open,
    latest_run,
    list_events,
    run_for_ticket,
)
from adlc.db.tables import Run
from adlc.privacy.redact import redact_data, redact_text


class PostgresRecorder:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        org_id: uuid.UUID,
        source: str = "jira",
    ) -> None:
        self._sessions = sessions
        self._org_id = org_id
        self._source = source

    async def start(self, ticket_key: str, title: str, repo: str, model: str) -> None:
        async with self._sessions() as session:
            item = await get_or_create_work_item(
                session, self._org_id, source=self._source, key=ticket_key, title=title, repo=repo
            )
            run = await latest_run(session, self._org_id, item.id)
            if run is None or not is_open(run):  # a repeated claim keeps the run in progress
                agent = await get_or_create_agent(session, self._org_id, model)
                session.add(
                    Run(
                        org_id=self._org_id,
                        work_item_id=item.id,
                        agent_id=agent.id,
                        stage=agent.stage,
                        attempt=run.attempt + 1 if run else 1,
                        status=RunStatus.running,
                        model=model,
                        started_at=datetime.now(UTC),
                    )
                )
            await session.commit()

    async def event(self, ticket_key: str, node: str, detail: dict[str, Any]) -> None:
        async with self._sessions() as session:
            item, run = await run_for_ticket(
                session, self._org_id, source=self._source, key=ticket_key
            )
            await add_event(
                session,
                self._org_id,
                actor_type=ActorType.agent,
                action=f"node.{node}",
                source="graph",
                work_item_id=item.id,
                run_id=run.id,
                payload=detail,
            )
            if "usd" in detail:  # keep the running totals on the run and the work item
                usd = Decimal(str(detail["usd"]))
                run.cost_usd += usd
                item.total_cost_usd += usd
                run.input_tokens += int(detail.get("input_tokens", 0))
                run.output_tokens += int(detail.get("output_tokens", 0))
            await session.commit()

    async def approval(
        self, ticket_key: str, gate: Gate, decision: Decision, by: str, comment: str = ""
    ) -> bool:
        async with self._sessions() as session:
            item, run = await run_for_ticket(
                session, self._org_id, source=self._source, key=ticket_key
            )
            user = await get_or_create_approver(session, self._org_id, by)
            try:
                await add_approval(
                    session,
                    self._org_id,
                    work_item_id=item.id,
                    run_id=run.id,
                    gate=gate,
                    decision=decision,
                    decided_by=user.id,
                    comment=redact_text(comment) or None,
                )
            except DuplicateApproval:
                return False
            await session.commit()
            return True

    async def artifact(self, ticket_key: str, kind: ArtifactKind, data: dict[str, Any]) -> str:
        async with self._sessions() as session:
            _, run = await run_for_ticket(
                session, self._org_id, source=self._source, key=ticket_key
            )
            saved = await add_artifact(
                session, self._org_id, run=run, kind=kind, data=redact_data(data)
            )
            await session.commit()
            return str(saved.id)

    async def load(self, artifact_id: str) -> dict[str, Any]:
        async with self._sessions() as session:
            found = await get_artifact(session, self._org_id, uuid.UUID(artifact_id))
            if found is None or found.data is None:
                raise LookupError(f"no artifact {artifact_id}")
            return dict(found.data)

    async def events(self, ticket_key: str) -> list[tuple[str, dict[str, Any]]]:
        async with self._sessions() as session:
            item, run = await run_for_ticket(
                session, self._org_id, source=self._source, key=ticket_key
            )
            rows = await list_events(session, self._org_id, item.id)
            prefix = "node."
            return [
                (e.action.removeprefix(prefix), dict(e.payload))
                for e in rows
                if e.run_id == run.id and e.action.startswith(prefix)
            ]

    async def find_active(self, signature: str, exclude_key: str) -> str | None:
        async with self._sessions() as session:
            return await find_active_ticket(
                session, self._org_id, source=self._source, signature=signature, exclude=exclude_key
            )

    async def finish(self, ticket_key: str, outcome: str) -> None:
        async with self._sessions() as session:
            item, run = await run_for_ticket(
                session, self._org_id, source=self._source, key=ticket_key
            )
            run.status = run_status_for(outcome)
            run.ended_at = datetime.now(UTC)
            item.status = work_item_status_for(outcome)
            await session.commit()
