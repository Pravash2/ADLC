"""The API behind the dashboard. (step 10.1)  `uv run adlc api`

It does what the CLI does, with the same functions: the dashboard is a second window onto the
runs, never a second brain.

There is no sign-in, so it only listens on this machine. Guards against a web page in your
browser talking to it: the Host header must be local, a write that names an Origin must name a
local one, and a body must be real JSON.
"""

import asyncio
import csv
import io
import statistics
import uuid
from collections.abc import Coroutine
from contextlib import suppress
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from starlette.middleware.trustedhost import TrustedHostMiddleware

from adlc.api import learning, login, overview, settings_edit, views
from adlc.core.config import DEFAULT_PATH
from adlc.core.enums import ActorType, ArtifactKind, Gate, WorkItemStatus
from adlc.core.models import GateAnswer
from adlc.db.lock import AlreadyRunning, runner_lock
from adlc.db.repos import add_event, get_or_create_agent, get_or_create_approver
from adlc.db.tables import Agent, Approval, Artifact, Event, Run, User, WorkItem
from adlc.graph.gates import approvers_for, why_not
from adlc.graph.poller import poll_once
from adlc.graph.runner import gate_waiting, thread_config
from adlc.ops.health import check_health
from adlc.ops.tracing import trace_url
from adlc.privacy.redact import redact_text
from adlc.serve import make_intake
from adlc.skills.files import write_skills
from adlc.skills.scan import scan
from adlc.wiring import Harness, configured, jira_mode

DEFAULT_TRACKER_URL = "https://jira.invalid"
RECORD_WAIT_SECONDS = 15


class ApprovalRequest(BaseModel):
    run_id: uuid.UUID
    artifact_id: uuid.UUID | None = None
    gate: Literal["spec", "merge"]
    decision: Literal["approved", "rejected", "changes_requested"]
    comment: str | None = None


class SettingsRequest(BaseModel):
    changes: list[settings_edit.Change]


# Which .env keys the Settings page reports as set or not set. Values never leave the server.
KEYS = {
    "Jira": ("jira_api_token", "jira_pat", "jira_cookie"),
    "OpenAI API key": ("openai_api_key",),
    "Anthropic API key": ("anthropic_api_key",),
    "GitHub token": ("github_token",),
    "Langfuse": ("langfuse_secret_key",),
    "Sentry": ("sentry_auth_token",),
    "Alert webhook": ("alert_webhook_url",),
}


class RepoToScan(BaseModel):
    repo_path: str


class TextRequest(BaseModel):
    text: str


def local_writes_only(request: Request) -> None:
    if request.method != "POST":
        return
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).hostname not in ("127.0.0.1", "localhost"):
        raise HTTPException(403, "only the dashboard on this machine may write")
    kind = request.headers.get("content-type", "").split(";")[0].strip()
    if request.headers.get("content-length", "0") != "0" and kind != "application/json":
        raise HTTPException(415, "send application/json")


async def branch_exists(repo: Path, branch: str) -> tuple[bool, str]:
    """Is the target branch in the local clone, as a branch or as origin's?"""
    for ref in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}"):
        process = await asyncio.create_subprocess_exec(
            "git", "-C", str(repo), "rev-parse", "--verify", "--quiet", ref,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        if await process.wait() == 0:
            return True, f"Clone found, and it has {branch}"
    return False, f"The clone has no branch {branch}: fetch it, or change the target branch"


def create_app(harness: Harness, user_name: str = "dashboard") -> FastAPI:
    app = FastAPI(title="adlc api", dependencies=[Depends(local_writes_only)])
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    sessions, org = harness.sessions, harness.org_id
    login.install(app, harness, harness.settings.adlc_login)

    def actor(request: Request) -> str:
        return login.who(request, user_name)

    background: set[asyncio.Task[None]] = set()
    answering: set[str] = set()

    def later(work: Coroutine[Any, Any, None], what: str) -> asyncio.Task[None]:
        """Keep a run going after the reply is sent. A fix can take many minutes."""

        async def guarded() -> None:
            try:
                await work
            except Exception as error:  # noqa: BLE001  the run is saved; serve recovers it
                print(f"{what} failed: {type(error).__name__}: {redact_text(str(error))[:300]}")

        task = asyncio.create_task(guarded())
        background.add(task)
        task.add_done_callback(background.discard)
        return task

    app.state.background = background

    async def saved_state(key: str) -> tuple[dict[str, Any], str | None]:
        snapshot = await harness.reading_graph(key).aget_state(thread_config(key))
        return dict(snapshot.values), gate_waiting(snapshot.next)

    async def busy() -> set[str]:
        return set(await harness.state.busy_tickets())

    def trace_link(key: str) -> str | None:
        s = harness.settings
        if not (s.langfuse_host and s.langfuse_public_key and s.langfuse_secret_key):
            return None  # no Langfuse: no trace was sent, so no link
        return trace_url(s.langfuse_host, s.langfuse_project_id, str(org), key)

    async def item_view(item: WorkItem, running: set[str]) -> dict[str, Any]:
        key = item.external_key
        state, gate = await saved_state(key)
        stage, status = views.board_position(
            gate, key in running or key in answering, state.get("outcome"), item.status
        )
        tracker_url = harness.settings.jira_url or DEFAULT_TRACKER_URL
        name = state.get("triage", {}).get("service", "")
        service = harness.config.find_service(name)
        view = views.work_item(
            item,
            state,
            stage,
            status,
            tracker_url,
            harness.config.caps.run_usd,
            service.repo if service else None,
            service.target_branch if service else None,
            trace_link(key),
        )
        # the project (a service in adlc.yaml) the ticket belongs to; None until triage sorts it
        return view | {"service": name if service else None}

    async def service_of(key: str) -> str | None:
        state, _ = await saved_state(key)
        return state.get("triage", {}).get("service") or None

    async def find_item(item_id: str) -> WorkItem:
        async with sessions() as session:
            stmt = select(WorkItem).where(WorkItem.org_id == org)
            try:
                stmt = stmt.where(WorkItem.id == uuid.UUID(item_id))
            except ValueError:
                stmt = stmt.where(WorkItem.external_key == item_id)
            item = (await session.execute(stmt)).scalars().first()
        if item is None:
            raise HTTPException(404, f"Work item {item_id} not found")
        return item

    # ---- reading ----

    @app.get("/health")
    async def health(response: Response) -> dict[str, Any]:
        problems = await check_health(sessions, org, harness.config)
        response.status_code = 503 if problems else 200
        return {"ok": not problems, "problems": [vars(p) for p in problems]}

    @app.get("/api/v1/health")
    async def health_page() -> dict[str, Any]:
        """The same checks as /health, one row each, for the dashboard's Health page.

        Always 200: a problem is data to show, not a failed request.
        """
        problems = await check_health(sessions, org, harness.config)
        codes = {p.code.split(":")[0]: p.message for p in problems}
        stuck = [p.message for p in problems if p.code.startswith("stuck:")]
        checks = [
            ("Runner", "runner_down", "adlc serve is running and picking up work"),
            ("Docker", "docker_down", "Docker answers, so fixes can run in a sandbox"),
            ("Day budget", "day_cap", "Spend today is under the day cap"),
            ("Leftover sandboxes", "orphans", "No old sandbox boxes are left over"),
        ]
        rows = [
            {"name": name, "ok": code not in codes, "detail": codes.get(code, fine)}
            for name, code, fine in checks
        ]
        rows.append(
            {
                "name": "Stuck tickets",
                "ok": not stuck,
                "detail": " ".join(stuck) or "Every running ticket is making progress",
            }
        )
        return {"ok": not problems, "checks": rows, "checked_at": datetime.now(UTC).isoformat()}

    @app.get("/api/v1/me")
    async def me(request: Request) -> dict[str, Any]:
        signed_in = getattr(request.state, "user", None)
        if signed_in is not None:
            return views.user(signed_in)
        async with sessions() as session:
            row = await get_or_create_approver(session, org, user_name)
            await session.commit()
            return views.user(row)

    @app.get("/api/v1/work-items")
    async def work_items(
        stage: str | None = None,
        status: str | None = None,
        q: str | None = None,
        service: str | None = None,
    ) -> list[dict[str, Any]]:
        async with sessions() as session:
            stmt = select(WorkItem).where(WorkItem.org_id == org).order_by(WorkItem.created_at)
            items = (await session.execute(stmt)).scalars().all()
        running = await busy()
        found = [await item_view(item, running) for item in items]
        return [
            x
            for x in found
            if (not stage or x["stage"] == stage)
            and (not status or x["status"] == status)
            and (not service or x["service"] == service)
            and (not q or q.lower() in f"{x['external_key']} {x['title']}".lower())
        ]

    @app.get("/api/v1/work-items/{item_id}")
    async def detail(item_id: str) -> dict[str, Any]:
        item = await find_item(item_id)
        shown = await item_view(item, await busy())
        async with sessions() as session:

            async def rows(table: Any, order: Any) -> list[Any]:
                stmt = select(table).where(table.org_id == org, table.work_item_id == item.id)
                return list((await session.execute(stmt.order_by(order))).scalars().all())

            runs = await rows(Run, Run.attempt.desc())
            artifacts = await rows(Artifact, Artifact.created_at)
            approvals = await rows(Approval, Approval.decided_at)
            events = await rows(Event, Event.id.desc())
            people = {
                u.id: u
                for u in (await session.execute(select(User).where(User.org_id == org))).scalars()
            }
        worked: dict[uuid.UUID, float] = {}
        for e in events:
            seconds = (e.payload or {}).get("seconds")
            if e.run_id and e.action.startswith("node.") and isinstance(seconds, int | float):
                worked[e.run_id] = worked.get(e.run_id, 0.0) + float(seconds)
        diffs = [a for a in artifacts if a.kind == ArtifactKind.diff and a.data]
        diff = str(diffs[-1].data.get("diff", "")) if diffs and diffs[-1].data else ""
        shown_artifacts = [
            views.artifact(a, diff) for a in reversed(artifacts) if a.kind in views.UI_KIND
        ]
        return {
            "item": shown,
            "runs": [views.run(r, shown["stage"], worked.get(r.id)) for r in runs],
            "artifacts": shown_artifacts,  # newest first: the panel takes the first match
            "approvals": [views.approval(a, people[a.decided_by]) for a in approvals],
            "events": [views.event(e, org) for e in events],
        }

    # ---- the gates ----

    @app.post("/api/v1/approvals")
    async def approve(body: ApprovalRequest, request: Request) -> dict[str, Any]:
        user_name = actor(request)
        async with sessions() as session:
            stmt = (
                select(WorkItem.external_key)
                .join(Run, Run.work_item_id == WorkItem.id)
                .where(Run.org_id == org, Run.id == body.run_id)
            )
            key = (await session.execute(stmt)).scalar_one_or_none()
        if key is None:
            raise HTTPException(404, "no such run")
        state, waiting = await saved_state(key)
        gate = "rca" if body.gate == "spec" else "merge"
        if waiting != gate or key in answering or key in await busy():
            raise HTTPException(409, f"{key} is not waiting at this gate")
        comment = (body.comment or "").strip()
        if body.decision != "approved" and not comment:
            raise HTTPException(422, "a comment is required")
        service = state.get("triage", {}).get("service", "")
        allowed = approvers_for(harness.config, service)
        signed_in = getattr(request.state, "user", None)  # with login on: name or email counts
        names = [signed_in.name, signed_in.email] if signed_in else [user_name]
        problems = [why_not(name, allowed) for name in names]
        if all(problems):
            raise HTTPException(403, problems[0])
        if gate == "rca":
            answer = GateAnswer(
                approve=body.decision == "approved",
                revise=body.decision == "changes_requested",
                by=user_name,
                note=comment,
            )
            if answer.revise and state.get("revisions"):
                raise HTTPException(409, "only one second look is allowed: approve or reject")
        else:
            if harness.watcher is not None:
                raise HTTPException(409, "merge or close the pull request on GitHub")
            if body.decision == "changes_requested":
                raise HTTPException(409, "a draft fix can only be merged or closed")
            answer = GateAnswer(merged=body.decision == "approved", by=user_name, note=comment)

        answering.add(key)
        task = later(harness.resume(key, answer), f"{key}: resume")
        task.add_done_callback(lambda _: answering.discard(key))

        if answer.revise:  # not a final decision, so there is no approval row
            async with sessions() as session:
                person = await get_or_create_approver(session, org, user_name)
                item = await find_item(key)
                await session.commit()
                return {
                    "id": str(uuid.uuid4()),
                    "work_item_id": str(item.id),
                    "run_id": str(body.run_id),
                    "artifact_id": str(body.artifact_id) if body.artifact_id else None,
                    "gate": body.gate,
                    "decision": body.decision,
                    "comment": redact_text(comment),
                    "decided_by": views.user(person),
                    "decided_at": views.when(person.created_at),
                }
        # The gate node records the decision first thing; wait for that row.
        for _ in range(RECORD_WAIT_SECONDS * 10):
            async with sessions() as session:
                found = (
                    select(Approval, User)
                    .join(User, User.id == Approval.decided_by)
                    .where(
                        Approval.org_id == org,
                        Approval.run_id == body.run_id,
                        Approval.gate == Gate(gate),
                    )
                )
                if row := (await session.execute(found)).first():
                    return views.approval(row[0], row[1])
            if task.done():
                break
            await asyncio.sleep(0.1)
        raise HTTPException(500, "the decision was not recorded; look at the API's log")

    @app.post("/api/v1/sync/jira")
    async def sync(request: Request) -> dict[str, int]:
        """Claim ready tickets now. If `adlc serve` is running, it does that itself."""
        if harness.tracker is None:
            raise HTTPException(409, "no tracker is configured (JIRA_URL, or ADLC_TICKETS)")
        async with sessions() as session:  # who pressed it, for the audit log
            await add_event(
                session, org, actor_type=ActorType.user, actor_id=actor(request),
                action="tracker.synced", source="dashboard", payload={},
            )  # fmt: skip
            await session.commit()
        if harness.is_jira:
            harness.check_ready_for_jira()
        picked = harness.config.labels.picked
        ready = [t for t in await harness.tracker.search_ready() if picked not in t.labels]

        async def claim() -> None:
            with suppress(AlreadyRunning):
                async with runner_lock(harness.engine):
                    await poll_once(make_intake(harness))

        task = later(claim(), "sync")
        with suppress(TimeoutError):  # fast runs are on the board when the button comes back
            await asyncio.wait_for(asyncio.shield(task), timeout=10)
        return {"created": len(ready), "updated": 0}

    @app.post("/api/v1/work-items/{item_id}/runs")
    async def start_run(item_id: str) -> None:
        raise HTTPException(409, "a run starts when the ticket is marked ready (Sync Jira)")

    # ---- agents, events, numbers ----

    async def agent_rows(name: str | None = None) -> list[dict[str, Any]]:
        async with sessions() as session:
            await get_or_create_agent(session, org, harness.config.models["rca"].model)
            await session.commit()
            stmt = select(Agent).where(Agent.org_id == org)
            if name:
                stmt = stmt.where(Agent.name == name)
            rows = (await session.execute(stmt.order_by(Agent.name, Agent.version))).scalars()
            return [views.agent(a) for a in rows]

    @app.get("/api/v1/agents")
    async def agents() -> list[dict[str, Any]]:
        return await agent_rows()

    @app.get("/api/v1/skills-and-tools")
    async def skills_and_tools(service: str | None = None) -> dict[str, Any]:
        """The plan, tools and skills for one service. No service: the first one."""
        config = harness.config
        name = service or next(iter(config.services))
        if name not in config.services:
            raise HTTPException(404, f"Unknown service {name}")
        chosen = config.services[name]
        return {
            "services": list(config.services),
            "service": name,
            "plan": overview.plan_for(config, name),
            "connections": overview.connections_for(
                harness.settings,
                config,
                chosen,
                jira_mode(harness.settings),
                harness.tracker is not None,
                harness.watcher is not None,
            ),
            "skills": overview.load_skills(overview.SKILLS_DIR, name),
        }

    @app.get("/api/v1/agents/{name}/versions")
    async def agent_versions(name: str) -> list[dict[str, Any]]:
        return await agent_rows(name)

    @app.post("/api/v1/agents")
    async def create_agent() -> None:
        raise HTTPException(409, "prompts live in the code and models in config/adlc.yaml")

    async def event_rows(
        actor_type: str | None = None, q: str | None = None
    ) -> list[dict[str, Any]]:
        async with sessions() as session:
            stmt = select(Event).where(Event.org_id == org).order_by(Event.id.desc()).limit(500)
            rows = (await session.execute(stmt)).scalars().all()
        found = [views.event(e, org) for e in rows]
        return [
            x
            for x in found
            if (not actor_type or x["actor_type"] == actor_type)
            and (not q or q.lower() in f"{x['action']} {x['payload']['message']}".lower())
        ]

    @app.get("/api/v1/events")
    async def events(actor_type: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
        return await event_rows(actor_type, q)

    @app.get("/api/v1/events/export.csv")
    async def export() -> Response:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["created_at", "actor_type", "actor_id", "action", "message"])
        for x in await event_rows():
            cells = [
                x["created_at"], x["actor_type"], x["actor_id"], x["action"],
                x["payload"]["message"],
            ]  # fmt: skip
            # a leading = + - @ would run as a formula in a spreadsheet
            writer.writerow([f"'{c}" if str(c)[:1] in "=+-@" else c for c in cells])
        return Response(out.getvalue(), media_type="text/csv")

    @app.get("/api/v1/projects")
    async def projects() -> list[dict[str, Any]]:
        """One card per service in adlc.yaml: its repo, how fixes ship, and its tickets now."""
        async with sessions() as session:
            stmt = select(WorkItem).where(WorkItem.org_id == org)
            items = (await session.execute(stmt)).scalars().all()
        running = await busy()
        found = [await item_view(item, running) for item in items]
        return [
            views.project(name, service, [x for x in found if x["service"] == name])
            for name, service in harness.config.services.items()
        ]

    @app.get("/api/v1/metrics")
    async def metrics(service: str | None = None) -> dict[str, Any]:
        async with sessions() as session:
            items = (
                (await session.execute(select(WorkItem).where(WorkItem.org_id == org)))
                .scalars()
                .all()
            )
        if service:  # only this project's tickets
            items = [i for i in items if await service_of(i.external_key) == service]
        async with sessions() as session:
            runs = (await session.execute(select(Run).where(Run.org_id == org))).scalars().all()
            stmt = select(Event.work_item_id, Event.created_at).where(
                Event.org_id == org, Event.action == "node.open_pr"
            )
            opened = {item: at for item, at in (await session.execute(stmt))}
        minutes = {
            item.id: round((opened[item.id] - item.created_at).total_seconds() / 60, 1)
            for item in items
            if item.id in opened
        }
        costs = sum((i.total_cost_usd for i in items), Decimal(0))
        done = [i for i in items if i.status == WorkItemStatus.done]
        # None means "not measured yet": the dashboard says so instead of showing a made-up 0.
        return {
            "ticket_to_pr_median_min": statistics.median(minutes.values()) if minutes else None,
            "agent_done_share": round(len(done) / len(items), 2) if items else None,
            "human_edit_rate": None,
            "escaped_bugs_per_story": None,
            "cost_per_story_usd": views.money(costs / len(items)) if items else None,
            "golden_eval_regressions": None,  # no eval cases in the dashboard yet
            "per_story": [
                {
                    "external_key": i.external_key,
                    "title": i.title,
                    "minutes": minutes.get(i.id),
                    "cost_usd": views.money(i.total_cost_usd),
                    "runs": sum(1 for r in runs if r.work_item_id == i.id),
                    "human_edit_lines": None,
                    "evals_passed": None,
                    "evals_total": None,
                }
                for i in items
            ],
        }

    @app.get("/api/v1/learning")
    async def learn(service: str | None = None) -> dict[str, Any]:
        """What people said at the gates, and what to change because of it. No model call."""
        async with sessions() as session:
            stmt = (
                select(Approval, WorkItem.external_key, User.name)
                .join(WorkItem, WorkItem.id == Approval.work_item_id)
                .join(User, User.id == Approval.decided_by)
                .where(Approval.org_id == org)
            )
            found = (await session.execute(stmt)).all()
        rows = [
            learning.Decided(
                key,
                "rca" if a.gate in ("spec", "rca") else a.gate,  # Gate 1 is stored as "spec"
                a.decision,
                a.comment or "",
                name,
                a.decided_at,
            )
            for a, key, name in found
            if not service or await service_of(key) == service
        ]
        return learning.summarize(rows)

    @app.get("/api/v1/evals/golden")
    async def golden() -> dict[str, Any]:
        """No eval cases yet (step 9.6): an empty report, not an invented pass."""
        return {
            "total_cases": 0, "passed_cases": 0, "failed_cases": 0, "pass_rate_pct": 0,
            "average_citation_score": 0, "regressions_count": 0, "is_passing": False,
            "results": [],
        }  # fmt: skip

    @app.post("/api/v1/evals/golden/run")
    async def run_golden() -> None:
        raise HTTPException(409, "run `uv run adlc eval` in a terminal: it can cost money")

    # ---- setup: read-only. Secrets are never accepted or shown over the web. ----

    @app.get("/api/v1/setup/status")
    async def setup_status() -> dict[str, Any]:
        s = harness.settings
        models = {m.provider for m in harness.config.models.values()}
        status = {
            "jira_connected": harness.tracker is not None,
            "github_connected": harness.watcher is not None,
            "langfuse_connected": bool(s.langfuse_host and s.langfuse_secret_key),
            "llm_configured": "mock" not in models,
        }
        # Only what this setup needs: GitHub only when PRs go there; Langfuse is optional.
        needed = {"jira_connected": "Jira", "llm_configured": "a model API key"}
        if harness.config.pull_requests == "github":
            needed["github_connected"] = "a GitHub token"
        missing = [label for flag, label in needed.items() if not status[flag]]
        # the label that puts a Jira bug in front of ADLC: the board's empty state names it
        intake = harness.config.labels.intake
        return status | {"is_complete": not missing, "missing": missing, "intake_label": intake}

    # ---- settings: edit listed fields of adlc.yaml; secrets stay in .env ----

    def config_path() -> Path:
        s = harness.settings
        return Path(s.adlc_config) if s.adlc_config else DEFAULT_PATH

    @app.get("/api/v1/settings")
    async def read_settings() -> dict[str, Any]:
        s = harness.settings
        keys = [
            {"name": name, "set": any(getattr(s, field) for field in fields)}
            for name, fields in KEYS.items()
        ]
        return settings_edit.view(harness.config) | {"keys": keys, "file": str(config_path())}

    @app.post("/api/v1/settings/check")
    async def check_settings(body: SettingsRequest) -> dict[str, Any]:
        checked = settings_edit.check(config_path(), body.changes)
        return {"diff": checked.diff, "problems": checked.problems}

    @app.post("/api/v1/settings")
    async def save_settings(body: SettingsRequest, request: Request) -> dict[str, Any]:
        checked = settings_edit.check(config_path(), body.changes)
        if checked.problems:
            raise HTTPException(422, "; ".join(checked.problems))
        if not checked.diff:
            return {"diff": [], "restart": False}
        settings_edit.save(config_path(), checked)
        harness.config = configured(harness.settings)  # this API uses it at once
        async with sessions() as session:
            await add_event(
                session,
                org,
                actor_type=ActorType.user,
                actor_id=actor(request),
                action="config.changed",
                source="dashboard",
                payload={"diff": checked.diff},
            )
            await session.commit()
        # adlc serve read the file when it started: it needs a restart to see the change
        return {"diff": checked.diff, "restart": True}

    @app.post("/api/v1/projects/scan")
    async def scan_project(body: RepoToScan) -> dict[str, Any]:
        """Draft a repo's target branch and skills from its local clone. Reads files only."""
        root = Path(body.repo_path.strip()).expanduser()
        if not body.repo_path.strip() or not root.is_dir():
            raise HTTPException(422, f"repo_path: there is no folder at {body.repo_path.strip()}")
        return (await asyncio.to_thread(scan, root)).as_json()

    @app.post("/api/v1/projects/{service}/skills")
    async def rescan_skills(service: str, request: Request) -> dict[str, Any]:
        """Scan the project's repo again and save its skills. Skills a person edited are kept."""
        found = harness.config.services.get(service)
        if found is None:
            raise HTTPException(404, f"no project called {service!r}")
        drafted = await asyncio.to_thread(scan, found.repo_path)
        done = write_skills(overview.SKILLS_DIR, service, drafted.skills)
        await record_skills(request, service, done)
        return done | {"target_branch": drafted.target_branch.name}

    async def record_skills(request: Request, service: str, done: dict[str, list[str]]) -> None:
        async with sessions() as session:
            await add_event(
                session, org, actor_type=ActorType.user, actor_id=actor(request),
                action="skills.written", source="dashboard", payload={"service": service} | done,
            )  # fmt: skip
            await session.commit()

    @app.post("/api/v1/projects/check")
    async def check_project(body: settings_edit.NewProject) -> dict[str, Any]:
        checked = settings_edit.add_project(config_path(), body)
        return {"diff": checked.diff, "problems": checked.problems}

    @app.post("/api/v1/projects")
    async def add_project(body: settings_edit.NewProject, request: Request) -> dict[str, Any]:
        """A new project, written to adlc.yaml. The runner sees it after a restart."""
        checked = settings_edit.add_project(config_path(), body)
        if checked.problems:
            raise HTTPException(422, "; ".join(checked.problems))
        settings_edit.save(config_path(), checked)
        harness.config = configured(harness.settings)
        async with sessions() as session:
            await add_event(
                session, org, actor_type=ActorType.user, actor_id=actor(request),
                action="config.changed", source="dashboard", payload={"diff": checked.diff},
            )  # fmt: skip
            await session.commit()
        name = body.name.strip()
        drafted = await asyncio.to_thread(scan, Path(body.repo_path.strip()).expanduser())
        wanted = [s for s in drafted.skills if body.skills is None or s.name in body.skills]
        done = write_skills(overview.SKILLS_DIR, name, wanted)
        await record_skills(request, name, done)
        return {"name": name, "restart": True, "skills": done["written"]}

    @app.get("/api/v1/settings/history")
    async def settings_history() -> list[dict[str, Any]]:
        async with sessions() as session:
            stmt = (
                select(Event)
                .where(Event.org_id == org, Event.action == "config.changed")
                .order_by(Event.created_at.desc())
                .limit(50)
            )
            rows = (await session.execute(stmt)).scalars().all()
        return [
            {"by": e.actor_id, "at": e.created_at.isoformat(), "diff": e.payload.get("diff", [])}
            for e in rows
        ]

    @app.post("/api/v1/settings/test/{what}")
    async def test_connection(what: str, service: str | None = None) -> dict[str, Any]:
        """Read-only checks: nothing is written anywhere and no paid model is called."""
        if what == "jira":
            if harness.tracker is None:
                return {"ok": False, "message": "Jira is not set up: add its keys to v2/.env"}
            try:
                found = await harness.tracker.search_ready()
            except Exception as error:  # any failure is the answer here, not a crash
                return {"ok": False, "message": f"Jira did not answer: {type(error).__name__}"}
            return {"ok": True, "message": f"Jira answers: {len(found)} ticket(s) ready now"}
        if what == "model":
            providers = {m.provider for m in harness.config.models.values()}
            if providers == {"mock"}:
                return {"ok": True, "message": "Mock models: free, no key needed"}
            s = harness.settings
            missing = [p for p in providers - {"mock"} if not getattr(s, f"{p}_api_key", None)]
            if missing:
                return {"ok": False, "message": f"No API key for {', '.join(missing)} in .env"}
            return {"ok": True, "message": f"Key set for {', '.join(sorted(providers))}"}
        if what == "repo":
            found_service = harness.config.find_service(service or "")
            if found_service is None:
                raise HTTPException(404, f"no project called {service!r}")
            problem = views.setup_problem(found_service)
            if problem:
                return {"ok": False, "message": problem}
            ok, message = await branch_exists(
                found_service.repo_path.expanduser(), found_service.target_branch
            )
            return {"ok": ok, "message": message}
        raise HTTPException(404, f"nothing to test called {what!r}")

    @app.post("/api/v1/setup/{action}")
    async def setup_write(action: str) -> None:
        raise HTTPException(409, "put secrets in v2/.env, then restart: the web never takes them")

    @app.post("/api/v1/telemetry/pii/redact")
    async def redact(body: TextRequest) -> dict[str, Any]:
        clean = redact_text(body.text)
        return {"redacted_text": clean, "findings": [], "has_pii": clean != body.text}

    return app
