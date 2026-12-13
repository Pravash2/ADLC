"""What the graph remembers (State) and what it may use from outside (Deps).

State is saved by the checkpointer after every node, so it holds small JSON-friendly values
only. Big things (evidence, diffs) are saved elsewhere and State keeps a reference to them.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, TypedDict

from adlc.core.config import AdlcConfig
from adlc.fakes import FakeTracker, MemoryEffectLog, MemoryRecorder
from adlc.fix.types import Fixer, Stopped
from adlc.graph.effects import EffectLog
from adlc.llm.base import LLM
from adlc.memory import Memory
from adlc.ports import ErrorSource, LogSearch, LogSource, PullRequests, Recorder, TicketWriter

EXITS = {
    "not_code_bug": "Not a code bug the agent can fix. Handing back to the team.",
    "needs_info": ("Not enough evidence (no stack trace and no logs). Please add the error ID."),
    "low_confidence": "Root cause confidence is low, so no fix was tried.",
    "rca_only": "RCA posted. This service is set to rca_only, so no fix was tried.",
    "rejected": "RCA rejected at Gate 1. No code was changed.",
    "could_not_fix": "Could not produce a passing, guard-clean fix within the limits.",
    "duplicate": "Another ticket already has a run for this same error, so this one stopped.",
    "budget": "The cost cap was reached, so the run stopped.",
    "pr_closed": "The draft PR was closed without a merge.",
    "push_refused": "GitHub did not accept the pull request. No branch was merged or changed.",
    "label_removed": "The agent label was removed from the ticket, so the run stopped.",
    "native_crash": (
        "Native mobile crash (Swift, Objective-C, Kotlin or Java frames). The agent fixes "
        "JavaScript and TypeScript only. Handing back to the team."
    ),
    "visual_only": (
        "Visual or layout bug. Automated tests cannot prove it is fixed, so handing back to "
        "the team."
    ),
    "stale_gate": (
        "Nobody answered the gate in time, so the run was closed. Start it again if the bug "
        "is still there."
    ),
    "code_moved": (
        "The code has changed since the release and the root cause no longer matches it. "
        "It may already be fixed, so no fix was tried."
    ),
    "rca_failed": (
        "Could not reach a root cause that checks out against the code and the logs "
        "(the answer was invalid, nothing was confirmed, or a limit was hit). "
        "Handing back to the team."
    ),
    "evidence_failed": (
        "Could not gather the evidence (the repository or the error source could not be read). "
        "Handing back to the team."
    ),
    "triage_failed": (
        "Triage could not be completed (the model's answer was not valid). "
        "Handing back to the team."
    ),
}


class State(TypedDict, total=False):
    """total=False: a key is missing until some node sets it."""

    ticket: dict[str, Any]
    spent: dict[str, str]  # stage -> USD as a string, see Budget.to_state()
    triage: dict[str, Any]
    signature: str  # which error this run is about, for the duplicate check
    evidence_ref: str  # the id of the evidence pack artifact (the pack itself is not in here)
    rca: dict[str, Any]
    rca_stop: str  # how the RCA agent loop stopped (a StopReason value)
    rca_dropped: list[str]  # claims grounding removed, with the reasons
    prompt_module: dict[str, Any]  # which bug-class module the RCA prompt used, and its version
    attempts: list[dict[str, Any]]
    next: str  # set by validate: "fix" to retry, "open_pr" to go on
    patch: str  # the diff of the attempt being judged; kept only if it passed
    patch_stopped: Stopped  # how that agent session ended
    patch_secrets: list[str]  # kinds of secret found; then `patch` is left empty
    patch_files: list[str]  # the files the attempt changed
    patch_note: str  # what the agent said at the end (redacted)
    attempt_result: dict[str, Any]  # the verdict, copied into the validate event
    pr: dict[str, Any]
    revise: bool  # set by gate_rca: go back to root_cause once more
    revisions: int  # how many times a reviewer asked for another look (at most 1)
    hint: str  # the reviewer's hint, redacted
    revised_by: str
    fix_base: str  # the commit the fix is written on (the target branch head)
    drift_note: str  # set when cited files changed since the release but the RCA still holds
    decision: dict[str, Any]  # what the human sent back at a gate
    exit_reason: str  # a key of EXITS; if set, the router sends the run to "exit"
    exit_detail: str
    outcome: str  # how the run ended: "merged" or an exit reason


@dataclass
class Deps:
    """Everything a node needs from outside. Tests pass fakes; production passes real ones."""

    config: AdlcConfig
    llms: dict[str, LLM]
    tracker: TicketWriter = field(default_factory=FakeTracker)
    effects: EffectLog = field(default_factory=MemoryEffectLog)
    log: list[str] = field(default_factory=list)  # a plain trail of what ran, for tests
    recorder: Recorder = field(default_factory=MemoryRecorder)  # the logbook and cargo hold
    errors: ErrorSource | None = None  # None: the evidence node is still a stub
    error_logs: LogSource | None = None
    log_search: LogSearch | None = None  # None: the RCA agent has no query_logs tool
    fixer: Fixer | None = None  # None: the fix node is still a stub
    prs: PullRequests | None = None  # None: the open_pr node is still a stub
    memory: Memory | None = None  # past merged fixes and notes; None: no memory
    use_serena: bool = False  # True: the RCA agent also gets find_symbol / find_references
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)  # tests pass a fixed time
