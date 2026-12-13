"""The small interfaces the graph uses to talk to the outside world.

A port says WHAT the graph needs; an adapter (Jira, a file, a fake) says HOW.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from adlc.core.enums import ArtifactKind, Decision, Gate
from adlc.core.models import ErrorEvent, LabelChange, LogLine, PullRequest, Ticket, TicketComment


class TicketWriter(Protocol):
    """Everything the graph may write to a ticket."""

    async def comment(self, key: str, body: str) -> None: ...

    async def add_label(self, key: str, label: str) -> None: ...

    async def remove_label(self, key: str, label: str) -> None: ...

    async def transition(self, key: str, status: str) -> None: ...


class WriteRefused(Exception):
    """The ticket may no longer be written to: a person removed the intake label."""


class Tracker(TicketWriter, Protocol):
    """The ticket system. Local mode: FileTracker. Trinet: Jira Data Center (step 3.4)."""

    async def search_ready(self) -> list[Ticket]: ...

    async def get(self, key: str) -> Ticket: ...

    async def comment_history(self, key: str) -> list[TicketComment]:
        """The ticket's comments with their authors, oldest first."""
        ...

    async def label_history(self, key: str) -> list[LabelChange]: ...


class SourceError(Exception):
    """An outside system (Sentry, Elastic) said no or could not be reached. Adapters raise a
    subclass; the evidence node decides whether the run can go on without it."""


class ErrorSource(Protocol):
    """Where the crash details come from. Local mode: recorded files. Mobile: Sentry (4.6)."""

    async def get(self, error_id: str) -> ErrorEvent | None: ...


class LogSource(Protocol):
    """Where the log lines come from. Local mode: recorded files. Assistant: Elastic (4.5)."""

    async def logs_for(self, event: ErrorEvent) -> list[LogLine]: ...


class LogSearch(Protocol):
    """Free-text search in the logs, for the RCA agent's query_logs tool."""

    async def search(self, query: str, around: str, hours: int) -> list[LogLine]:
        """Lines containing `query` within `hours` either side of the time `around`."""
        ...


class Recorder(Protocol):
    """The logbook (events) and the cargo hold (artifacts) of every run.

    Postgres in production, memory in fast tests. One ticket has at most one run in progress;
    every method after `start` finds it by the ticket key.
    """

    async def start(self, ticket_key: str, title: str, repo: str, model: str) -> None:
        """Make sure the work item exists and open a run (or keep the one in progress)."""
        ...

    async def approval(
        self, ticket_key: str, gate: Gate, decision: Decision, by: str, comment: str = ""
    ) -> bool:
        """Write down who decided what at a gate. The first decision of a run wins: False (and
        nothing written) if this run already has one for this gate, so a replay is harmless."""
        ...

    async def event(self, ticket_key: str, node: str, detail: dict[str, Any]) -> None:
        """Append one line to the log: this node finished. Never edited afterwards."""
        ...

    async def artifact(self, ticket_key: str, kind: ArtifactKind, data: dict[str, Any]) -> str:
        """Save a big blob, redacted, and return its id. The graph state keeps only the id."""
        ...

    async def load(self, artifact_id: str) -> dict[str, Any]:
        """Read an artifact back by id."""
        ...

    async def events(self, ticket_key: str) -> list[tuple[str, dict[str, Any]]]:
        """The (node, detail) lines of this ticket's latest run, oldest first."""
        ...

    async def find_active(self, signature: str, exclude_key: str) -> str | None:
        """The key of another ticket whose run is still in progress and whose evidence node
        recorded this error signature. None if there is none."""
        ...

    async def finish(self, ticket_key: str, outcome: str) -> None:
        """Close the run: its status follows from how the graph ended."""
        ...


# A dataclass, not Pydantic: we build it ourselves, so there is nothing to validate.
@dataclass(frozen=True)
class PRDraft:
    """Everything needed to open a pull request."""

    key: str
    branch: str
    title: str
    body: str
    patch: str  # the git diff, exactly as it passed the checks
    service: str = ""  # which repository in adlc.yaml
    base_sha: str = ""  # the commit the patch was written on; "": the target branch head


class PullRequests(Protocol):
    """Where a fix goes for review. Local mode: files (8.1). Later: GitHub (8.2)."""

    async def open(self, draft: PRDraft) -> PullRequest:
        """Open a DRAFT pull request. Safe to call again after a crash."""
        ...


class PRError(Exception):
    """The pull request could not be opened, read or written."""


@dataclass(frozen=True)
class PRState:
    status: str  # "open", "merged" or "closed"
    by: str = ""  # who merged it
    sha: str = ""  # the head commit now


@dataclass(frozen=True)
class CIResult:
    status: str  # "pending", "passed" or "failed"
    failed: tuple[str, ...] = ()  # names of the red checks


class PRWatcher(Protocol):
    """Reading a pull request after it is open, and leaving a note on it. Never merging."""

    async def state(self, pr: PullRequest) -> PRState: ...

    async def checks(self, pr: PullRequest, sha: str) -> CIResult: ...

    async def comment(self, pr: PullRequest, body: str) -> None: ...
