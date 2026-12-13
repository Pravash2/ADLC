"""One test suite, run against every Tracker adapter. If it passes for the file tracker and for
Jira, then nothing above the port needs to know which one it holds."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from adlc.adapters.tracker.file import FileTracker, scenario_tickets
from adlc.adapters.tracker.jira_dc import JiraDCTracker, make_client
from adlc.core.models import LabelChange
from adlc.ports import Tracker
from tests.fakes_jira import FakeJira

SCENARIO = (
    Path(__file__).resolve().parents[2] / "fixtures/scenarios/coverage-keyerror/scenario.json"
)
STATUS, LABEL, PROJECT = "ready-for-agent", "ready-for-agent", "SCRUM"


@dataclass
class Harness:
    """What a contract test needs, whatever the adapter."""

    tracker: Tracker
    comments: Callable[[str], list[str]]  # key -> the comment texts on that ticket
    as_user: Callable[[str], Tracker]  # name -> a tracker acting as that person


def file_harness(tmp_path: Path) -> Harness:
    path = tmp_path / "tracker.json"
    seed = FileTracker(path, STATUS, LABEL)
    seed.seed(scenario_tickets(SCENARIO))
    return Harness(
        tracker=seed,
        comments=seed.comments,
        as_user=lambda name: FileTracker(path, STATUS, LABEL, actor=name),
    )


def jira_harness(tmp_path: Path) -> Harness:
    server = FakeJira()
    for t in scenario_tickets(SCENARIO):
        server.add_issue(t.key, t.summary, t.description, t.labels, t.status)

    def tracker_for(user: str) -> JiraDCTracker:
        client = make_client(
            "https://jira.example.com", server.pat, transport=server.transport(user)
        )
        return JiraDCTracker(client, PROJECT, STATUS, LABEL)

    return Harness(
        tracker=tracker_for("adlc-bot"),
        comments=lambda key: server.comments[key],
        as_user=tracker_for,
    )


@pytest.fixture(params=["file", "jira"])
def h(request: pytest.FixtureRequest, tmp_path: Path) -> Harness:
    return file_harness(tmp_path) if request.param == "file" else jira_harness(tmp_path)


async def test_search_ready_needs_the_status_and_the_intake_label(h: Harness) -> None:
    assert [t.key for t in await h.tracker.search_ready()] == ["SCRUM-101"]


async def test_get_returns_the_ticket_fields(h: Harness) -> None:
    ticket = await h.tracker.get("SCRUM-101")
    assert ticket.summary.startswith("Answer API returns 500")
    assert ticket.labels == ["ready-for-agent"]
    assert ticket.status == "ready-for-agent"
    assert ticket.error_id == "DEMO-1"
    assert (await h.tracker.get("SCRUM-102")).status == "In Progress"


async def test_an_unknown_ticket_is_a_key_error(h: Harness) -> None:
    with pytest.raises(KeyError):
        await h.tracker.get("NOPE-1")
    with pytest.raises(KeyError):
        await h.tracker.comment("NOPE-1", "hello")


async def test_comment_and_transition(h: Harness) -> None:
    await h.tracker.comment("SCRUM-101", "hello")
    await h.tracker.transition("SCRUM-101", "Done")
    assert h.comments("SCRUM-101") == ["hello"]
    assert (await h.tracker.get("SCRUM-101")).status == "Done"
    assert await h.tracker.search_ready() == []


async def test_add_label_twice_changes_nothing_the_second_time(h: Harness) -> None:
    await h.tracker.add_label("SCRUM-101", "adlc-picked")
    await h.tracker.add_label("SCRUM-101", "adlc-picked")
    assert sorted((await h.tracker.get("SCRUM-101")).labels) == ["adlc-picked", "ready-for-agent"]
    assert await h.tracker.label_history("SCRUM-101") == [
        LabelChange(label="adlc-picked", action="added", by=_agent_name(h))
    ]


async def test_remove_label_records_who_did_it_and_stops_search(h: Harness) -> None:
    human = h.as_user("sam")
    await human.remove_label("SCRUM-101", "ready-for-agent")
    await human.remove_label("SCRUM-101", "ready-for-agent")  # not there any more: nothing happens
    assert await h.tracker.search_ready() == []
    assert await h.tracker.label_history("SCRUM-101") == [
        LabelChange(label="ready-for-agent", action="removed", by="sam")
    ]


def _agent_name(h: Harness) -> str:
    """The file tracker's agent is called "agent"; the Jira one is the bot account."""
    return "adlc-bot" if isinstance(h.tracker, JiraDCTracker) else "agent"


async def test_comment_history_has_the_authors_oldest_first(h: Harness) -> None:
    await h.as_user("sam").comment("SCRUM-101", "first")
    await h.as_user("priya").comment("SCRUM-101", "second")
    history = await h.tracker.comment_history("SCRUM-101")
    assert [(c.by, c.body) for c in history] == [("sam", "first"), ("priya", "second")]
    with pytest.raises(KeyError):
        await h.tracker.comment_history("NOPE-1")
