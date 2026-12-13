from pathlib import Path

import pytest

from adlc.adapters.tracker.file import FileTracker, scenario_tickets
from adlc.core.models import LabelChange
from adlc.ports import Tracker

SCENARIO = (
    Path(__file__).resolve().parents[2] / "fixtures/scenarios/coverage-keyerror/scenario.json"
)


def make(tmp_path: Path, actor: str = "agent") -> FileTracker:
    tracker = FileTracker(tmp_path / "tracker.json", "ready-for-agent", "ready-for-agent", actor)
    tracker.seed(scenario_tickets(SCENARIO))
    return tracker


def test_the_file_tracker_fits_the_port(tmp_path: Path) -> None:
    tracker: Tracker = make(tmp_path)
    assert tracker is not None


async def test_search_ready_needs_the_status_and_the_intake_label(
    tmp_path: Path,
) -> None:
    ready = await make(tmp_path).search_ready()
    assert [t.key for t in ready] == ["SCRUM-101"]  # 102 has the wrong status, 103 no label


async def test_get_and_unknown_key(tmp_path: Path) -> None:
    tracker = make(tmp_path)
    assert (await tracker.get("SCRUM-102")).status == "In Progress"
    with pytest.raises(KeyError):
        await tracker.get("NOPE-1")


async def test_comment_and_transition(tmp_path: Path) -> None:
    tracker = make(tmp_path)
    await tracker.comment("SCRUM-101", "hello")
    await tracker.transition("SCRUM-101", "Done")
    assert tracker.comments("SCRUM-101") == ["hello"]
    assert (await tracker.get("SCRUM-101")).status == "Done"
    assert await tracker.search_ready() == []


async def test_add_label_twice_changes_nothing_the_second_time(tmp_path: Path) -> None:
    tracker = make(tmp_path)
    await tracker.add_label("SCRUM-101", "adlc-picked")
    await tracker.add_label("SCRUM-101", "adlc-picked")
    assert (await tracker.get("SCRUM-101")).labels == ["ready-for-agent", "adlc-picked"]
    assert await tracker.label_history("SCRUM-101") == [
        LabelChange(label="adlc-picked", action="added", by="agent")
    ]


async def test_remove_label_records_who_did_it_and_stops_search(tmp_path: Path) -> None:
    make(tmp_path)  # seeds the file
    human = FileTracker(
        tmp_path / "tracker.json", "ready-for-agent", "ready-for-agent", actor="sam"
    )
    await human.remove_label("SCRUM-101", "ready-for-agent")
    await human.remove_label("SCRUM-101", "ready-for-agent")  # not there any more: nothing happens
    assert await human.search_ready() == []
    assert await human.label_history("SCRUM-101") == [
        LabelChange(label="ready-for-agent", action="removed", by="sam")
    ]


async def test_changes_survive_a_new_instance_and_leave_no_temp_file(
    tmp_path: Path,
) -> None:
    await make(tmp_path).add_label("SCRUM-101", "adlc-picked")
    again = FileTracker(tmp_path / "tracker.json", "ready-for-agent", "ready-for-agent")
    assert "adlc-picked" in (await again.get("SCRUM-101")).labels
    assert not list(tmp_path.glob("*.tmp"))
