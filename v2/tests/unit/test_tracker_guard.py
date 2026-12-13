from pathlib import Path

import pytest

from adlc.adapters.tracker.file import FileTracker, scenario_tickets
from adlc.guards.tracker_guard import MAX_COMMENT, GuardError, TrackerGuard
from adlc.ports import TicketWriter

SCENARIO = (
    Path(__file__).resolve().parents[2] / "fixtures/scenarios/coverage-keyerror/scenario.json"
)


def setup(tmp_path: Path) -> tuple[FileTracker, TrackerGuard]:
    tracker = FileTracker(tmp_path / "tracker.json", "ready-for-agent", "ready-for-agent")
    tracker.seed(scenario_tickets(SCENARIO))
    return tracker, TrackerGuard(tracker, "SCRUM-101", "ready-for-agent", "SCRUM")


def human_removes_the_label(tmp_path: Path) -> FileTracker:
    return FileTracker(tmp_path / "tracker.json", "ready-for-agent", "ready-for-agent", actor="sam")


def test_the_guard_can_stand_in_for_a_tracker(tmp_path: Path) -> None:
    _, guard = setup(tmp_path)
    writer: TicketWriter = guard
    assert writer is not None


async def test_writes_to_the_runs_own_ticket_work(tmp_path: Path) -> None:
    tracker, guard = setup(tmp_path)
    await guard.comment("SCRUM-101", "hello")
    await guard.add_label("SCRUM-101", "adlc-picked")
    await guard.remove_label("SCRUM-101", "adlc-picked")
    await guard.transition("SCRUM-101", "In Progress")
    assert tracker.comments("SCRUM-101") == ["hello"]
    assert (await tracker.get("SCRUM-101")).status == "In Progress"
    assert (await tracker.get("SCRUM-101")).labels == ["ready-for-agent"]


async def test_writing_to_another_ticket_fails_and_changes_nothing(
    tmp_path: Path,
) -> None:
    tracker, guard = setup(tmp_path)
    with pytest.raises(GuardError, match="SCRUM-102"):
        await guard.comment("SCRUM-102", "sneaky")
    with pytest.raises(GuardError):
        await guard.add_label("SCRUM-102", "x")
    with pytest.raises(GuardError):
        await guard.remove_label("SCRUM-102", "ready-for-agent")
    with pytest.raises(GuardError):
        await guard.transition("SCRUM-102", "Done")
    assert tracker.comments("SCRUM-102") == []
    assert (await tracker.get("SCRUM-102")).labels == ["ready-for-agent"]
    assert (await tracker.get("SCRUM-102")).status == "In Progress"


def test_a_ticket_from_another_project_cannot_even_start(tmp_path: Path) -> None:
    tracker = FileTracker(tmp_path / "tracker.json", "ready-for-agent", "ready-for-agent")
    with pytest.raises(GuardError, match="project"):
        TrackerGuard(tracker, "OTHER-1", "ready-for-agent", "SCRUM")


async def test_removing_the_intake_label_stops_every_write(tmp_path: Path) -> None:
    tracker, guard = setup(tmp_path)
    await guard.comment("SCRUM-101", "first")  # the label is still there
    await human_removes_the_label(tmp_path).remove_label("SCRUM-101", "ready-for-agent")
    with pytest.raises(GuardError, match="ready-for-agent"):
        await guard.comment("SCRUM-101", "second")  # the ticket was read again
    with pytest.raises(GuardError):
        await guard.add_label("SCRUM-101", "adlc-picked")
    with pytest.raises(GuardError):
        await guard.transition("SCRUM-101", "Done")
    assert tracker.comments("SCRUM-101") == ["first"]


async def test_a_very_long_comment_is_cut(tmp_path: Path) -> None:
    tracker, guard = setup(tmp_path)
    await guard.comment("SCRUM-101", "x" * (MAX_COMMENT + 500))
    assert len(tracker.comments("SCRUM-101")[0]) == MAX_COMMENT
