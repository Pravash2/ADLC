"""Every way a run can end early gives one comment, the exit label and an outcome. (8.4)
And the merge gate on a real pull request: merged, closed, CI green and red. (8.3, 8.5)"""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.adapters.tracker.file import FileTracker
from adlc.core.config import load_config
from adlc.core.cost import BudgetExceeded
from adlc.core.models import GateAnswer, PullRequest, Ticket
from adlc.core.outcome import run_status_for
from adlc.fakes import FakeTracker, MemoryRecorder
from adlc.graph.build import build_graph
from adlc.graph.gate_poller import GatePoll, Waiting, poll_gates
from adlc.graph.poller import Intake, poll_once
from adlc.graph.runner import gate_waiting, resume, thread_config, view
from adlc.graph.state import EXITS, Deps
from adlc.graph.trace import traced
from adlc.guards.tracker_guard import TrackerGuard
from adlc.ports import CIResult, PRDraft, PRError, PRState

KEY = "SCRUM-1"
TICKET = Ticket(key=KEY, summary="crash", status="ready-for-agent", labels=["ready-for-agent"])
THREAD: Any = {"configurable": {"thread_id": KEY}}
PLANNED = [
    "not_code_bug",
    "needs_info",
    "low_confidence",
    "rejected",
    "could_not_fix",
    "push_refused",
    "budget",
    "pr_closed",
    "label_removed",
    "duplicate",
    "code_moved",
    "stale_gate",
    "rca_only",
]


def test_every_planned_reason_has_a_message() -> None:
    assert set(PLANNED) <= set(EXITS)


@pytest.mark.parametrize("reason", sorted(EXITS))
async def test_each_exit_reason(reason: str) -> None:
    tracker, recorder = FakeTracker(), MemoryRecorder()
    app: Any = build_graph(
        Deps(config=load_config(), llms={}, tracker=tracker, recorder=recorder), InMemorySaver()
    )
    await app.ainvoke({"ticket": TICKET.model_dump()}, THREAD)
    tracker.comments.clear()
    tracker.labels.clear()
    # Put the run just past a node that decided to leave, then let the graph carry on.
    await app.aupdate_state(THREAD, {"exit_reason": reason}, as_node="drift_check")
    await app.ainvoke(None, THREAD)
    values = app.get_state(THREAD).values
    assert values["outcome"] == reason
    assert run_status_for(reason)  # it maps to a run status
    if reason == "label_removed":
        assert (tracker.comments, tracker.labels, tracker.removed) == ([], [], [])
    else:
        assert len(tracker.comments) == 1 and EXITS[reason] in tracker.comments[0][1]
        assert tracker.labels == [(KEY, "adlc-exit")]
        assert tracker.removed == [(KEY, "adlc-picked")]


async def test_a_budget_error_anywhere_is_the_budget_exit() -> None:
    deps = Deps(config=load_config(), llms={})

    async def node(state: Any) -> dict[str, Any]:
        raise BudgetExceeded("run", Decimal("2.05"), Decimal("3"))

    await deps.recorder.start(KEY, "t", "r", "m")
    update = await traced("fix", deps)(node)({"ticket": {"key": KEY}})
    assert update == {"exit_reason": "budget"}


async def test_a_label_removed_in_the_middle_of_a_run_ends_it_cleanly(tmp_path: Path) -> None:
    tracker = FileTracker(tmp_path / "t.json", "ready-for-agent", "ready-for-agent")
    tracker.seed([TICKET.model_copy(update={"labels": []})])  # already taken away
    guard = TrackerGuard(tracker, KEY, "ready-for-agent", "SCRUM")
    app: Any = build_graph(
        Deps(config=load_config(), llms={}, tracker=guard, recorder=MemoryRecorder()),
        InMemorySaver(),
    )
    await app.ainvoke({"ticket": TICKET.model_dump()}, THREAD)
    assert app.get_state(THREAD).values["outcome"] == "label_removed"
    assert await tracker.comment_history(KEY) == []


async def test_an_exited_ticket_is_not_claimed_again() -> None:
    started: list[str] = []

    class Ready(FakeTracker):
        async def search_ready(self) -> list[Ticket]:
            return [TICKET.model_copy(update={"labels": ["ready-for-agent", "adlc-exit"]})]

    async def start(ticket: Ticket) -> None:
        started.append(ticket.key)

    async def zero() -> Any:
        return 0

    intake = Intake(
        tracker=Ready(),  # type: ignore[arg-type]
        caps=load_config().caps,
        picked_label="adlc-picked",
        start=start,
        active=zero,
        spent_today=zero,
        paused=zero,
        exited_label="adlc-exit",
    )
    assert await poll_once(intake) == [] and started == []


# --- Gate 2 on a pull request -------------------------------------------------------------


class Hub:
    """A pretend GitHub: opens a draft, and answers with whatever the test sets."""

    def __init__(self) -> None:
        self.status = PRState("open", sha="abc")
        self.ci = CIResult("pending")
        self.notes: list[str] = []
        self.refuse = False

    async def open(self, draft: PRDraft) -> PullRequest:
        if self.refuse:
            raise PRError("GitHub said 403")
        return PullRequest(
            branch=draft.branch, title=draft.title, url="https://pr/7", number=7, repo="o/r"
        )

    async def state(self, pr: PullRequest) -> PRState:
        return self.status

    async def checks(self, pr: PullRequest, sha: str) -> CIResult:
        return self.ci

    async def comment(self, pr: PullRequest, body: str) -> None:
        self.notes.append(body)


class World:
    def __init__(self, tmp_path: Path) -> None:
        config = load_config()
        self.tracker = FileTracker(tmp_path / "t.json", "ready-for-agent", "ready-for-agent")
        self.tracker.seed([TICKET])
        self.guard = TrackerGuard(self.tracker, KEY, "ready-for-agent", "SCRUM")
        self.hub = Hub()
        deps = Deps(
            config=config,
            llms={},
            tracker=self.guard,
            recorder=MemoryRecorder(),
            prs=self.hub,
        )
        self.graph: Any = build_graph(deps, InMemorySaver())

        async def parked() -> list[str]:
            return [KEY]

        async def waiting(key: str) -> Waiting:
            saved = await self.graph.aget_state(thread_config(key))
            pr = saved.values.get("pr")
            fields = set(PullRequest.model_fields)
            found = PullRequest(**{k: v for k, v in pr.items() if k in fields}) if pr else None
            return Waiting(gate_waiting(saved.next), "mobile-app", found)

        async def send(key: str, answer: GateAnswer) -> None:
            await resume(self.graph, key, answer)

        async def since(key: str) -> None:
            return None

        self.poll = GatePoll(
            config=config,
            tracker=self.tracker,
            writer=lambda key: self.guard,
            parked=parked,
            waiting=waiting,
            resume=send,
            parked_since=since,
            prs=self.hub,
        )

    async def to_pr(self) -> None:
        """Start, approve, and put a real patch in so that open_pr uses the PR adapter."""
        await self.graph.ainvoke({"ticket": TICKET.model_dump()}, THREAD)
        await self.graph.aupdate_state(THREAD, {"patch": "diff"}, as_node="validate")
        await self.graph.ainvoke(None, THREAD)

    async def comments(self) -> list[str]:
        return [c.body for c in await self.tracker.comment_history(KEY)]

    async def outcome(self) -> str | None:
        run = await view(self.graph, KEY)
        assert run is not None
        return run.outcome


async def test_merged_moves_the_ticket_to_done(tmp_path: Path) -> None:
    world = World(tmp_path)
    await world.to_pr()
    world.hub.status = PRState("merged", by="sam", sha="abc")
    assert await poll_gates(world.poll) == [(KEY, "merged")]
    assert await world.outcome() == "merged"
    assert (await world.tracker.get(KEY)).status == "Done"


async def test_a_closed_pr_is_an_exit(tmp_path: Path) -> None:
    world = World(tmp_path)
    await world.to_pr()
    world.hub.status = PRState("closed", sha="abc")
    assert await poll_gates(world.poll) == [(KEY, "closed")]
    assert await world.outcome() == "pr_closed"


@pytest.mark.parametrize(
    ("ci", "words"),
    [(CIResult("passed"), "CI passed"), (CIResult("failed", ("lint",)), "CI failed")],
)
async def test_ci_is_reported_exactly_once(tmp_path: Path, ci: CIResult, words: str) -> None:
    world = World(tmp_path)
    await world.to_pr()
    assert await poll_gates(world.poll) == []  # still running
    world.hub.ci = ci
    assert await poll_gates(world.poll) == [(KEY, f"ci {ci.status}")]
    assert await poll_gates(world.poll) == []
    assert len([c for c in await world.comments() if words in c]) == 1
    assert len(world.hub.notes) == 1 and words in world.hub.notes[0]
    assert await world.outcome() is None  # still waiting for a person; no retry


async def test_a_refused_push_is_a_clean_exit(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.hub.refuse = True
    await world.to_pr()
    if await world.outcome() is None:
        await world.graph.ainvoke(Command(resume={"approve": True, "by": "sam"}), THREAD)
    assert await world.outcome() == "push_refused"
    assert any("403" in c for c in await world.comments())
