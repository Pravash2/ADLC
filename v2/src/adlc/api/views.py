"""Turn our rows and saved graph state into the JSON shapes the dashboard expects.

The shapes are fixed by apps/admin/src/lib/api/schemas.ts. Where our names differ (our Gate 1 is
"rca", the UI calls it "spec"), the translation happens here and nowhere else.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from adlc.core.config import Service
from adlc.core.enums import ArtifactKind, Stage, WorkItemStatus
from adlc.core.models import RootCause
from adlc.db.tables import Agent, Approval, Artifact, Event, Run, User, WorkItem
from adlc.privacy.redact import redact_data, redact_text
from adlc.rca.comment import format_rca

DECIDED = ("rejected", "rca_only", "pr_closed")
# our gate name <-> the UI's
UI_GATE = {"rca": "spec", "merge": "merge"}
UI_KIND = {
    ArtifactKind.rca: "spec",
    ArtifactKind.pr: "pr",
    ArtifactKind.test_log: "test_report",
    ArtifactKind.triage: "triage",
}


def when(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def money(value: Decimal) -> str:
    return format(max(value, Decimal(0)), "f")


def ships_as(target_branch: str | None) -> str | None:
    """How a merged fix reaches users, read from the branch it merges into."""
    if not target_branch:
        return None
    if target_branch.startswith("ota/"):
        return f"OTA update to Staging ({target_branch})"
    if target_branch.startswith("release/"):
        return f"Store release ({target_branch})"
    return f"Merge into {target_branch}"


def web_url(value: str | None) -> str | None:
    """Only a real web link: a local pull request is a file path."""
    return value if value and value.startswith(("http://", "https://")) else None


def board_position(
    gate: str | None, busy: bool, outcome: str | None, status: WorkItemStatus
) -> tuple[Stage, WorkItemStatus]:
    """Which column a ticket sits in, from where its graph is."""
    if busy:
        return Stage.build, WorkItemStatus.running
    if gate == "rca":
        return Stage.plan, WorkItemStatus.waiting_approval
    if gate == "merge":
        return Stage.test, WorkItemStatus.waiting_approval
    if outcome == "merged":
        return Stage.release, WorkItemStatus.done
    if outcome in DECIDED:  # a person (or the config) said stop here: nothing left to do
        return Stage.plan, WorkItemStatus.done
    if outcome == "label_removed":
        return Stage.build, WorkItemStatus.cancelled
    if outcome and status == WorkItemStatus.done:  # handed back: a person has to take over
        return Stage.plan, WorkItemStatus.blocked
    if outcome:
        return Stage.build, status
    return Stage.fix, status


def work_item(
    item: WorkItem,
    state: dict[str, Any],
    stage: Stage,
    status: WorkItemStatus,
    tracker_url: str,
    cost_limit: Decimal,
    repo: str | None = None,
    target_branch: str | None = None,
    trace_url: str | None = None,
) -> dict[str, Any]:
    pr = state.get("pr") or {}
    local = str(pr.get("url") or "")
    return {
        "id": str(item.id),
        "source": item.source,
        "external_key": item.external_key,
        "external_url": f"{tracker_url.rstrip('/')}/browse/{item.external_key}",
        "title": redact_text(item.title),
        "description": redact_text((state.get("ticket") or {}).get("description", ""))[:2000],
        "repo": repo or item.repo,  # triage knows it; the row was made before triage
        "epic": item.epic or "",
        "sprint": item.sprint or "",
        "story_points": None,
        "stage": stage,
        "status": status,
        "branch_name": pr.get("branch"),
        "pr_url": web_url(pr.get("url")),
        # a local "pull request" is a patch file: name it, since a browser cannot open the path
        "patch_file": None
        if web_url(local) or not local
        else Path(local).with_suffix(".patch").name,
        "ships_as": ships_as(target_branch),
        "trace_url": trace_url,  # this ticket's trace in Langfuse, when Langfuse is set up
        "total_cost_usd": money(item.total_cost_usd),
        "cost_limit_usd": money(cost_limit),
        "created_at": when(item.created_at),
        "updated_at": when(item.updated_at),
    }


def run(row: Run, stage: Stage, agent_seconds: float | None = None) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "work_item_id": str(row.work_item_id),
        "agent_id": str(row.agent_id),
        "stage": stage,
        "attempt": row.attempt,
        "status": row.status,
        "model": row.model,
        "input_tokens": row.input_tokens,
        "output_tokens": row.output_tokens,
        "cost_usd": money(row.cost_usd),
        "steps_used": row.steps_used,
        "error": row.error,
        "langfuse_trace_id": row.langfuse_trace_id,
        "started_at": when(row.started_at or row.created_at),
        "ended_at": when(row.ended_at) if row.ended_at else None,
        # time the agent worked, not counting the hours a run waits at a gate
        "agent_seconds": round(agent_seconds, 1) if agent_seconds is not None else None,
    }


def passed(flag: object) -> str:
    return "passed" if flag else "FAILED"


def content_of(row: Artifact, diff: str) -> str:
    data = row.data or {}
    if row.kind == ArtifactKind.rca:
        try:
            return format_rca(RootCause.model_validate(data))
        except ValueError:
            return str(data.get("summary", ""))
    if row.kind == ArtifactKind.pr:
        body = f"# {data.get('title', 'Draft fix')}\n\nBranch: `{data.get('branch', '')}`\n\n"
        body += str(data.get("body", ""))
        return body + (f"\n\n```diff\n{diff[:20000]}\n```" if diff else "")
    if row.kind == ArtifactKind.test_log:
        lines = [
            f"**Attempt {data.get('number')}**",
            f"- Tests: {passed(data.get('tests_passed'))}",
            f"- Lint: {passed(data.get('lint_passed'))}",
            *[f"- Rule broken: {v}" for v in data.get("violations", [])],
            "",
            "```",
            str(data.get("test_output", ""))[-4000:],
            "```",
        ]
        return "\n".join(lines)
    return str(data)


def artifact(row: Artifact, diff: str = "") -> dict[str, Any]:
    data = row.data or {}
    return {
        "id": str(row.id),
        "run_id": str(row.run_id),
        "work_item_id": str(row.work_item_id),
        "kind": UI_KIND[row.kind],
        "version": row.version,
        "content_md": content_of(row, diff),
        "url": web_url(data.get("url")),
        "data": redact_data(data),
        "created_at": when(row.created_at),
    }


def user(row: User) -> dict[str, Any]:
    email = row.email.replace("@local.invalid", "@localhost.example")
    return {"id": str(row.id), "email": email, "name": row.name, "role": row.role}


def approval(row: Approval, decided_by: User) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "work_item_id": str(row.work_item_id),
        "run_id": str(row.run_id),
        "artifact_id": str(row.artifact_id) if row.artifact_id else None,
        "gate": UI_GATE.get(row.gate, row.gate),
        "decision": row.decision,
        "comment": row.comment,
        "decided_by": user(decided_by),
        "decided_at": when(row.decided_at),
    }


def message_of(action: str, payload: dict[str, Any]) -> str:
    parts = [action.removeprefix("node.")]
    for key in ("seconds", "usd", "model", "exit_reason", "outcome", "ticket"):
        if key in payload:
            parts.append(f"{key}={payload[key]}")
    return " ".join(parts)


def event(row: Event, org_id: uuid.UUID) -> dict[str, Any]:
    payload = dict(row.payload)
    level = "warn" if "exit_reason" in payload else "info"
    return {
        "id": str(uuid.uuid5(org_id, str(row.id))),
        "work_item_id": str(row.work_item_id) if row.work_item_id else None,
        "run_id": str(row.run_id) if row.run_id else None,
        "actor_type": row.actor_type,
        "actor_id": row.actor_id or "adlc",
        "action": row.action,
        "source": row.source,
        "payload": payload | {"level": level, "message": message_of(row.action, payload)},
        "created_at": when(row.created_at),
    }


def agent(row: Agent) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "stage": row.stage,
        "name": row.name,
        "version": row.version,
        "model": row.model,
        "system_prompt": row.system_prompt,
        "allowed_tools": row.allowed_tools or [],
        "max_steps": row.max_steps,
        "cost_limit_usd": money(row.cost_limit_usd),
        "is_active": row.is_active,
        "created_at": when(row.created_at),
    }


def setup_problem(service: Service) -> str | None:
    """What stops ADLC from fixing this repo yet, in plain words. None when it is ready."""
    if service.repo.startswith("your-org/"):
        return "The repo in adlc.yaml is still a placeholder"
    if not service.repo_path.expanduser().is_dir():
        return f"No local clone at {service.repo_path}"
    return None


def project(name: str, service: Service, items: list[dict[str, Any]]) -> dict[str, Any]:
    """A project card: one service and what its tickets are doing now. Money stays a string."""
    spent = sum((Decimal(x["total_cost_usd"]) for x in items), Decimal(0))
    return {
        "name": name,
        "repo": service.repo,
        "ships_as": ships_as(service.target_branch),
        "setup_problem": setup_problem(service),
        "tickets": len(items),
        "waiting_for_you": sum(x["status"] == "waiting_approval" for x in items),
        "running": sum(x["status"] == "running" for x in items),
        "done": sum(x["status"] == "done" for x in items),
        "spent_usd": money(spent),
    }
