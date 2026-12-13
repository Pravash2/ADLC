"""The shapes that travel through the harness."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Confidence = Literal["low", "medium", "high"]


class Model(BaseModel):
    """Base for every model: unknown keys are an error."""

    model_config = ConfigDict(extra="forbid")


class EvidenceItem(Model):
    """One claim, tied to a real line of code."""

    claim: str
    file: str
    line: Annotated[int, Field(ge=1)]
    log_quote: str = ""


class RootCause(Model):
    """Why the bug happens. A language model writes this, so check everything."""

    summary: Annotated[str, Field(min_length=20)]
    evidence: Annotated[list[EvidenceItem], Field(min_length=1)]
    ruled_out: list[str]
    fix_plan: Annotated[str, Field(min_length=10)]
    files_to_change: Annotated[list[str], Field(min_length=1)]
    confidence: Confidence
    lesson: str = ""  # one line to remember for similar bugs


class Ticket(Model):
    """The incoming bug report. Frozen: no later step may rewrite it."""

    model_config = ConfigDict(frozen=True)

    key: str
    summary: str
    description: str = ""
    labels: list[str] = Field(default_factory=list)
    status: str
    error_id: str | None = None  # the Sentry or log id, if the ticket has one


class Triage(Model):
    """The quick first sorting, written by the small model."""

    bug_class: Literal["code", "config", "data", "infra", "unknown"]
    service: str
    can_handle: bool
    reason: Annotated[str, Field(min_length=5)]
    # Facts the model reports. Our code decides what to do about them (graph/triage.py).
    native_crash: bool = False  # Swift, Objective-C, Kotlin or Java frames
    visual_only: bool = False  # a layout or look problem that a Jest test cannot prove fixed
    prompt_bug: bool = False  # the assistant's prompt or answer quality, not code logic


class StackFrame(Model):
    """One line of a crash's stack trace."""

    file: str
    line: Annotated[int, Field(ge=1)]
    function: str
    context: str = ""  # the source line, if the error tool sent it


class LogLine(Model):
    ts: str
    level: str
    message: str
    trace_id: str = ""
    count: Annotated[int, Field(ge=1)] = 1  # how many near-identical lines this stands for


class ErrorEvent(Model):
    """One production error, from Sentry or from the logs."""

    error_id: str
    title: str
    first_seen: str
    release: str = ""
    platform: str = ""
    os: str = ""  # e.g. "Android 14"
    device: str = ""  # e.g. "Pixel 8"
    symbolicated: bool = True  # False: only minified frames came back (source maps missing)
    frames: list[StackFrame] = Field(default_factory=list)
    breadcrumbs: list[LogLine] = Field(default_factory=list)  # what happened just before


class Commit(Model):
    sha: str
    date: str
    author: str
    message: str
    files: list[str]


class CodeSnippet(Model):
    file: str
    start: Annotated[int, Field(ge=1)]
    end: Annotated[int, Field(ge=1)]
    text: str


class EvidencePack(Model):
    """Everything the root-cause agent starts with."""

    base_sha: str  # the code version all of this was read from
    event: ErrorEvent
    logs: list[LogLine] = Field(default_factory=list)
    commits: list[Commit] = Field(default_factory=list)
    snippets: list[CodeSnippet] = Field(default_factory=list)
    deploy_tags: list[str] = Field(default_factory=list)  # newest first
    report: str = ""  # the ticket's own words, when there is no crash to read

    @property
    def is_empty(self) -> bool:
        """No stack frames, no logs and no report: ask for more information."""
        return not self.event.frames and not self.logs and not self.report


class Attempt(Model):
    """One try at fixing the bug."""

    number: Annotated[int, Field(ge=1)]
    stopped: Literal["done", "max_steps", "budget", "timeout", "error"]
    tests_passed: bool
    lint_passed: bool
    test_output: str = ""
    lint_output: str = ""
    files_changed: list[str] = Field(default_factory=list)
    lines_changed: Annotated[int, Field(ge=0)] = 0
    violations: list[str] = Field(default_factory=list)  # filled by the diff guard
    agent_note: str = ""

    @property
    def passed(self) -> bool:
        """Worked out from the facts, so nobody can just claim it."""
        return self.tests_passed and self.lint_passed and not self.violations


class PullRequest(Model):
    branch: str
    title: str
    url: str  # a file path in local mode
    draft: bool = True
    number: int | None = None  # GitHub only: how its state and checks are read
    repo: str = ""
    sha: str = ""  # the commit we pushed


class GateAnswer(Model):
    """What a human sends back at a gate. Gate 1 uses `approve`, Gate 2 uses `merged`."""

    approve: bool | None = None
    merged: bool | None = None
    revise: bool = False  # Gate 1: not yet; look again, using `note` as a hint
    by: str = ""
    note: str = ""
    stale: bool = False  # nobody answered in time: sent by the gate poller, never by a person
    removed: bool = False  # the intake label was taken off (kill switch): also the poller's


class TicketComment(Model):
    """One comment on a ticket."""

    by: str
    body: str


class LabelChange(Model):
    """One row of a ticket's label history: who added or removed which label."""

    label: str
    action: Literal["added", "removed"]
    by: str
