from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from adlc.adapters.tracker.file import FileTracker
from adlc.core.config import AdlcConfig, load_config
from adlc.core.enums import Decision, Gate
from adlc.core.models import GateAnswer, Ticket
from adlc.fakes import MemoryRecorder
from adlc.graph.build import build_graph
from adlc.graph.gate_poller import GatePoll, Waiting, poll_gates
from adlc.graph.runner import gate_waiting, resume, start, thread_config, view
from adlc.graph.state import Deps
from adlc.guards.tracker_guard import TrackerGuard

KEY = "SCRUM-1"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


class World:
    """A file tracker, a real graph waiting at Gate 1, and a gate poller over both."""

    def __init__(self, tmp_path: Path, approvers: list[str] | None = None) -> None:
        config = load_config()
        approvers = ["sam", "priya"] if approvers is None else approvers
        self.config: AdlcConfig = config.model_copy(update={"approvers": approvers})
        self.path = tmp_path / "tickets.json"
        self.tracker = self.person("agent")
        self.tracker.seed(
            [Ticket(key=KEY, summary="crash", status="ready-for-agent", labels=["ready-for-agent"])]
        )
        self.recorder = MemoryRecorder()
        self.guard = TrackerGuard(self.tracker, KEY, "ready-for-agent", "SCRUM")
        deps = Deps(config=self.config, llms={}, tracker=self.guard, recorder=self.recorder)
        self.graph: Any = build_graph(deps, InMemorySaver())
        self.parked = [KEY]
        self.since: datetime | None = NOW  # when the run stopped at its gate
        self.now = NOW

    def person(self, name: str) -> FileTracker:
        """The same ticket file, with changes recorded as made by `name`."""
        return FileTracker(self.path, "ready-for-agent", "ready-for-agent", actor=name)

    async def start(self) -> None:
        await start(self.graph, await self.tracker.get(KEY))

    def poll(self) -> GatePoll:
        async def parked() -> list[str]:
            return self.parked

        async def waiting(key: str) -> Waiting:
            saved = await self.graph.aget_state(thread_config(key))
            service = saved.values.get("triage", {}).get("service", "")
            return Waiting(gate_waiting(saved.next), service)

        async def send(key: str, answer: GateAnswer) -> None:
            await resume(self.graph, key, answer)

        async def since(key: str) -> datetime | None:
            return self.since

        return GatePoll(
            config=self.config,
            tracker=self.tracker,
            writer=lambda key: self.guard,
            parked=parked,
            waiting=waiting,
            resume=send,
            parked_since=since,
            clock=lambda: self.now,
        )

    async def gate(self) -> str | None:
        run = await view(self.graph, KEY)
        assert run is not None
        return run.waiting_on

    async def labels(self) -> list[str]:
        return (await self.tracker.get(KEY)).labels

    def decisions(self) -> list[tuple[Decision, str]]:
        return [
            (d, who) for (_, _, g), (d, who, _) in self.recorder.approvals.items() if g == Gate.rca
        ]


async def waiting_world(tmp_path: Path, approvers: list[str] | None = None) -> World:
    world = World(tmp_path, approvers)
    await world.start()
    assert await world.gate() == "rca"
    return world


async def test_nothing_happens_without_an_answer(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    assert await poll_gates(world.poll()) == []
    assert await world.gate() == "rca"


async def test_an_approvers_label_resumes_the_run_and_is_recorded(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    assert await poll_gates(world.poll()) == [(KEY, "approved")]
    assert await world.gate() == "merge"  # the fix and the PR ran; gate 2 now
    assert world.decisions() == [(Decision.approved, "sam")]


async def test_a_rejection_label_ends_the_run(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("priya").add_label(KEY, "adlc-rca-rejected")
    assert await poll_gates(world.poll()) == [(KEY, "rejected")]
    run = await view(world.graph, KEY)
    assert run is not None and run.outcome == "rejected"
    assert world.decisions() == [(Decision.rejected, "priya")]


async def test_the_used_labels_are_taken_off(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    await poll_gates(world.poll())
    labels = await world.labels()
    assert "adlc-rca-approved" not in labels and "adlc-rca-ready" not in labels


async def test_a_second_poll_does_nothing(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    await poll_gates(world.poll())
    assert await poll_gates(world.poll()) == []


async def test_a_stranger_is_ignored_answered_and_their_label_removed(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("mallory").add_label(KEY, "adlc-rca-approved")
    assert await poll_gates(world.poll()) == [(KEY, "refused")]
    assert await world.gate() == "rca"
    assert "adlc-rca-approved" not in await world.labels()
    assert world.tracker.comments(KEY)[-1] == (
        "ADLC ignored the adlc-rca-approved label: mallory is not an approver for this service."
    )
    assert world.decisions() == []


async def test_after_a_refusal_a_real_approver_can_still_approve(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("mallory").add_label(KEY, "adlc-rca-approved")
    await poll_gates(world.poll())
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    assert await poll_gates(world.poll()) == [(KEY, "approved")]


async def test_the_agent_cannot_approve_its_own_work(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path, approvers=["agent", "sam"])
    await world.person("agent").add_label(KEY, "adlc-rca-approved")
    assert await poll_gates(world.poll()) == [(KEY, "refused")]
    assert await world.gate() == "rca"


async def test_with_no_approvers_configured_a_label_does_nothing_but_say_so(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path, approvers=[])
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    assert await poll_gates(world.poll()) == [(KEY, "refused")]
    assert "no approvers are configured" in world.tracker.comments(KEY)[-1]


async def test_the_kill_switch_stops_a_label_from_resuming(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    await world.person("sam").remove_label(KEY, "ready-for-agent")
    comments = await world.tracker.comment_history(KEY)
    assert await poll_gates(world.poll()) == [(KEY, "removed")]
    run = await view(world.graph, KEY)
    assert run is not None and run.outcome == "label_removed"  # not "approved"
    assert world.decisions() == []
    assert await world.tracker.comment_history(KEY) == comments  # not one more write


async def test_a_run_that_is_not_at_gate_1_is_left_alone(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    await poll_gates(world.poll())  # now at the merge gate
    await world.person("sam").add_label(KEY, "adlc-rca-rejected")
    assert await poll_gates(world.poll()) == []
    assert await world.gate() == "merge"


async def test_one_failing_ticket_does_not_stop_the_others(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    world.parked = ["SCRUM-404", KEY]  # the first one is not in the tracker
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    poll = world.poll()

    async def waiting(key: str) -> Waiting:
        if key == "SCRUM-404":
            raise RuntimeError("tracker is down")
        return await world.poll().waiting(key)

    poll.waiting = waiting
    assert await poll_gates(poll) == [(KEY, "approved")]


# --- step 6.3: nobody answers ---------------------------------------------------------------


def stopped(world: World) -> list[str]:
    return [c for c in world.tracker.comments(KEY) if c.startswith("ADLC stopped here")]


@pytest.mark.parametrize("waited", [timedelta(days=13), timedelta(days=14)])
async def test_up_to_14_days_a_run_keeps_waiting(tmp_path: Path, waited: timedelta) -> None:
    world = await waiting_world(tmp_path)
    world.now = NOW + waited
    assert await poll_gates(world.poll()) == []
    assert await world.gate() == "rca" and stopped(world) == []


async def test_past_14_days_the_run_ends_with_exactly_one_comment(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    world.now = NOW + timedelta(days=14, seconds=1)
    assert await poll_gates(world.poll()) == [(KEY, "stale")]
    assert await poll_gates(world.poll()) == []  # a second look does nothing
    run = await view(world.graph, KEY)
    assert run is not None and run.outcome == "stale_gate"
    assert len(stopped(world)) == 1 and "Nobody answered" in stopped(world)[0]
    assert world.decisions() == []  # nobody decided anything


async def test_the_timeout_comes_from_the_config(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    world.config = world.config.model_copy(update={"gate_timeout_days": 2})
    world.now = NOW + timedelta(days=3)
    assert await poll_gates(world.poll()) == [(KEY, "stale")]


async def test_the_merge_gate_goes_stale_too(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    await poll_gates(world.poll())
    assert await world.gate() == "merge"
    world.now = NOW + timedelta(days=15)
    assert await poll_gates(world.poll()) == [(KEY, "stale")]
    run = await view(world.graph, KEY)
    assert run is not None and run.outcome == "stale_gate"


async def test_an_answer_found_late_still_counts(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    world.now = NOW + timedelta(days=30)  # the runner was down
    assert await poll_gates(world.poll()) == [(KEY, "approved")]


async def test_a_strangers_label_does_not_keep_a_stale_run_alive(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("mallory").add_label(KEY, "adlc-rca-approved")
    world.now = NOW + timedelta(days=15)
    assert await poll_gates(world.poll()) == [(KEY, "stale")]
    assert any("ADLC ignored" in c for c in world.tracker.comments(KEY))


async def test_the_kill_switch_also_stops_the_timeout(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").remove_label(KEY, "ready-for-agent")
    world.now = NOW + timedelta(days=15)
    assert await poll_gates(world.poll()) == [(KEY, "removed")]
    run = await view(world.graph, KEY)
    assert run is not None and run.outcome == "label_removed"


async def test_with_no_known_wait_time_nothing_goes_stale(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    world.since = None
    world.now = NOW + timedelta(days=100)
    assert await poll_gates(world.poll()) == []


# --- step 6.3: the approvers are told ----------------------------------------------------------


def rca_comment(world: World) -> str:
    return next(c for c in world.tracker.comments(KEY) if c.startswith("ADLC root cause"))


async def test_the_rca_comment_mentions_the_approvers(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    assert rca_comment(world).endswith("\nReviewers: [~sam] [~priya]")


async def test_with_no_approvers_there_is_no_mention_line(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path, approvers=[])
    assert "Reviewers" not in rca_comment(world)


async def test_the_pr_is_given_the_same_people_as_reviewers(tmp_path: Path) -> None:
    world = await waiting_world(tmp_path)
    await world.person("sam").add_label(KEY, "adlc-rca-approved")
    await poll_gates(world.poll())
    saved = await world.graph.aget_state(thread_config(KEY))
    assert saved.values["pr"]["reviewers"] == ["sam", "priya"]
