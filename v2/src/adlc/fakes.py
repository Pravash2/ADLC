"""In-memory stand-ins for the outside world. Tests use them, and so do Deps' defaults."""

from dataclasses import dataclass, field
from typing import Any

from adlc.core.enums import ArtifactKind, Decision, Gate, RunStatus
from adlc.core.outcome import run_status_for
from adlc.privacy.redact import redact_data, redact_text


@dataclass
class FakeTracker:
    """Remembers what was posted. `fail_label` makes add_label raise once for that label."""

    comments: list[tuple[str, str]] = field(default_factory=list)
    labels: list[tuple[str, str]] = field(default_factory=list)
    removed: list[tuple[str, str]] = field(default_factory=list)
    moved: list[tuple[str, str]] = field(default_factory=list)  # (key, new status)
    fail_label: str | None = None

    async def remove_label(self, key: str, label: str) -> None:
        self.removed.append((key, label))

    async def transition(self, key: str, status: str) -> None:
        self.moved.append((key, status))

    async def comment(self, key: str, body: str) -> None:
        self.comments.append((key, body))

    async def add_label(self, key: str, label: str) -> None:
        if self.fail_label == label:
            self.fail_label = None
            raise RuntimeError("tracker is down")
        self.labels.append((key, label))


@dataclass
class MemoryEffectLog:
    """A done list that lives in RAM. Fine for tests; useless across a real restart."""

    keys: set[str] = field(default_factory=set)

    async def seen(self, key: str) -> bool:
        return key in self.keys

    async def record(self, key: str) -> None:
        self.keys.add(key)


@dataclass
class MemoryRecorder:
    """The logbook and the cargo hold in RAM. Same behaviour as PostgresRecorder, no database."""

    runs: dict[str, list[RunStatus]] = field(default_factory=dict)  # ticket -> status per attempt
    logs: dict[str, list[list[tuple[str, dict[str, Any]]]]] = field(default_factory=dict)
    saved: dict[str, tuple[str, ArtifactKind, dict[str, Any]]] = field(default_factory=dict)
    # (ticket, run number, gate) -> (decision, who, comment)
    approvals: dict[tuple[str, int, Gate], tuple[Decision, str, str]] = field(default_factory=dict)

    async def start(self, ticket_key: str, title: str, repo: str, model: str) -> None:
        attempts = self.runs.setdefault(ticket_key, [])
        if attempts and attempts[-1] is RunStatus.running:
            return  # a run is already in progress: a repeated claim must not open a second one
        attempts.append(RunStatus.running)
        self.logs.setdefault(ticket_key, []).append([])

    def _latest(self, ticket_key: str) -> list[tuple[str, dict[str, Any]]]:
        if ticket_key not in self.logs:
            raise LookupError(f"no run for {ticket_key}: start() was not called")
        return self.logs[ticket_key][-1]

    async def approval(
        self, ticket_key: str, gate: Gate, decision: Decision, by: str, comment: str = ""
    ) -> bool:
        self._latest(ticket_key)
        slot = (ticket_key, len(self.runs[ticket_key]), gate)
        if slot in self.approvals:
            return False
        self.approvals[slot] = (decision, by, redact_text(comment))
        return True

    async def event(self, ticket_key: str, node: str, detail: dict[str, Any]) -> None:
        self._latest(ticket_key).append((node, dict(detail)))

    async def artifact(self, ticket_key: str, kind: ArtifactKind, data: dict[str, Any]) -> str:
        self._latest(ticket_key)  # fails if there is no run
        artifact_id = f"artifact-{len(self.saved) + 1}"
        self.saved[artifact_id] = (ticket_key, kind, redact_data(data))
        return artifact_id

    async def load(self, artifact_id: str) -> dict[str, Any]:
        return self.saved[artifact_id][2]

    async def events(self, ticket_key: str) -> list[tuple[str, dict[str, Any]]]:
        return list(self._latest(ticket_key))

    async def find_active(self, signature: str, exclude_key: str) -> str | None:
        for key, attempts in self.runs.items():
            if key == exclude_key or not attempts or attempts[-1] is not RunStatus.running:
                continue
            if any(
                d.get("signature") == signature for n, d in self.logs[key][-1] if n == "evidence"
            ):
                return key
        return None

    async def finish(self, ticket_key: str, outcome: str) -> None:
        self._latest(ticket_key)
        self.runs[ticket_key][-1] = run_status_for(outcome)
