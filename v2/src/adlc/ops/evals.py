"""The golden eval set: past bugs with a known answer, replayed through the root-cause step. (9.6)

    uv run adlc eval            every case in v2/evals/cases/, reports in docs/evals/

Each run uses mode rca_only: no fix, no ticket write, nothing saved to the database. A case
scores the files (code can judge that) and the cause (only you can: write true or false for the
case in docs/evals/labels.yaml, keyed by the answer's short hash, so a new answer needs a new
label). The report shows the change from the last run, which is the point: run it before and
after every prompt or model change.
"""

import hashlib
import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, ConfigDict

from adlc.core.config import AdlcConfig
from adlc.core.models import ErrorEvent, LogLine, Ticket
from adlc.evidence.git import run_git
from adlc.fakes import FakeTracker, MemoryRecorder
from adlc.graph.build import build_graph
from adlc.graph.state import Deps
from adlc.llm.base import LLM
from adlc.llm.types import JsonResult, Message, StepResult, ToolSpec


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    service: str
    base_sha: str  # the commit the bug was in (a release tag also works)
    ticket: Ticket
    event: ErrorEvent
    logs: list[LogLine] = []
    expected_files: list[str]
    expected_cause: str


class Score(BaseModel):
    id: str
    service: str
    files_ok: bool
    cause_ok: bool | None  # None: not labelled yet
    answer: str  # short hash of the cause, for the labels file
    outcome: str
    usd: Decimal
    steps: int


class Source:
    """The error and the logs, exactly as the case file recorded them."""

    def __init__(self, case: Case, sha: str) -> None:
        self.case, self.sha = case, sha

    async def get(self, error_id: str) -> ErrorEvent | None:
        return self.case.event.model_copy(update={"release": self.sha})

    async def logs_for(self, event: ErrorEvent) -> list[LogLine]:
        return list(self.case.logs)


class Counted:
    """Passes every call on, and counts the root-cause agent's turns."""

    def __init__(self, inner: LLM) -> None:
        self.inner, self.steps = inner, 0

    @property
    def model(self) -> str:
        return self.inner.model

    async def complete_json(
        self,
        key: str,
        system: str,
        messages: list[Message],
        schema: dict[str, Any],
        max_tokens: int,
    ) -> JsonResult:
        return await self.inner.complete_json(key, system, messages, schema, max_tokens)

    async def step(
        self,
        key: str,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        max_tokens: int,
    ) -> StepResult:
        self.steps += 1
        return await self.inner.step(key, system, messages, tools, max_tokens)


def load_cases(folder: Path) -> list[Case]:
    return [Case.model_validate_json(p.read_text()) for p in sorted(folder.glob("*.json"))]


def short_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:8]


async def run_case(
    case: Case, config: AdlcConfig, llms: dict[str, LLM], labels: dict[str, Any]
) -> Score:
    recorder = MemoryRecorder()
    repo = config.services[case.service].repo_path.expanduser()
    found = await run_git(repo, "rev-parse", "--verify", f"{case.base_sha}^{{commit}}")
    source = Source(case, found.strip())
    rca_only = config.model_copy(update={"mode": "rca_only"})
    rca_only.services = {
        name: s.model_copy(update={"mode": "rca_only"}) for name, s in config.services.items()
    }
    deps = Deps(
        config=rca_only,
        llms=llms,
        tracker=FakeTracker(),
        recorder=recorder,
        errors=source,
        error_logs=source,
    )
    counted = Counted(llms["rca"])
    deps.llms = llms | {"rca": counted}
    graph = build_graph(deps, InMemorySaver())
    ticket = case.ticket.model_copy(update={"error_id": case.event.error_id})
    state: Any = await graph.ainvoke(
        {"ticket": ticket.model_dump()}, {"configurable": {"thread_id": ticket.key}}
    )
    rca = state.get("rca") or {}
    answer = short_hash(rca.get("summary", ""))
    return Score(
        id=case.id,
        service=case.service,
        files_ok=set(case.expected_files) <= set(rca.get("files_to_change", [])),
        cause_ok=(labels.get(case.id) or {}).get(answer) if rca else False,
        answer=answer if rca else "none",
        outcome=state.get("outcome", "no answer"),
        usd=sum((Decimal(v) for v in state.get("spent", {}).values()), Decimal(0)),
        steps=counted.steps,
    )


def mark(value: bool | None) -> str:
    return {True: "yes", False: "NO", None: "label me"}[value]


def totals(scores: list[Score]) -> dict[str, Any]:
    return {
        "cases": len(scores),
        "files": sum(s.files_ok for s in scores),
        "cause": sum(s.cause_ok is True for s in scores),
        "usd": str(sum((s.usd for s in scores), Decimal(0))),
    }


def report(service: str, scores: list[Score], before: dict[str, Any] | None, model: str) -> str:
    now = totals(scores)
    lines = [f"# Root-cause evals: {service}", "", f"Model: {model}", ""]
    for name in ("files", "cause"):
        line = f"- Right {name}: {now[name]} of {now['cases']}"
        if before is not None:
            line += f" (change: {now[name] - before[name]:+d})"
        lines.append(line)
    lines += [
        f"- Cost: ${now['usd']}",
        "",
        "| case | files | cause | answer | outcome | steps | USD |",
    ]
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    lines += [
        f"| {s.id} | {mark(s.files_ok)} | {mark(s.cause_ok)} | {s.answer} | {s.outcome} "
        f"| {s.steps} | {s.usd} |"
        for s in scores
    ]
    return "\n".join(lines) + "\n"


async def run_evals(
    cases: list[Case], config: AdlcConfig, llms: Callable[[], dict[str, LLM]], out: Path
) -> list[Score]:
    out.mkdir(parents=True, exist_ok=True)
    labels_file = out / "labels.yaml"
    labels = yaml.safe_load(labels_file.read_text()) if labels_file.exists() else {}
    scores = [await run_case(case, config, llms(), labels or {}) for case in cases]
    for service in sorted({s.service for s in scores}):
        mine = [s for s in scores if s.service == service]
        saved = out / f"{service}.json"
        before = json.loads(saved.read_text()) if saved.exists() else None
        text = report(service, mine, before, config.models["rca"].model)
        (out / f"{service}.md").write_text(text)
        saved.write_text(json.dumps(totals(mine)))
    return scores
