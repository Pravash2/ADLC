"""The evidence node with minified frames, failing sources and duplicate tickets."""

from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.core.models import ErrorEvent, LogLine
from adlc.fakes import FakeTracker, MemoryRecorder
from adlc.graph.build import build_graph
from adlc.ports import SourceError
from tests.world import make_deps, ticket

EVENT = ErrorEvent(error_id="DEMO-1", title="x", first_seen="2026-12-08T09:58:00+00:00")


class OneEvent:
    def __init__(self, event: ErrorEvent | None = None, boom: bool = False) -> None:
        self.event, self.boom = event, boom

    async def get(self, error_id: str) -> ErrorEvent | None:
        if self.boom:
            raise SourceError("sentry is down")
        return self.event


class BrokenLogs:
    async def logs_for(self, event: ErrorEvent) -> list[LogLine]:
        raise SourceError("elastic is down")


def mkdir(path: Path) -> Path:
    path.mkdir()
    return path


def thread(name: str) -> Any:
    return {"configurable": {"thread_id": name}}


def comments(tracker: FakeTracker) -> str:
    return " | ".join(body for _, body in tracker.comments)


async def test_minified_frames_hand_back_naming_the_release_to_upload_maps_for(
    tmp_path: Path,
) -> None:
    tracker = FakeTracker()
    minified = EVENT.model_copy(update={"symbolicated": False, "release": "1.4.2"})
    deps = make_deps(tmp_path, MemoryRecorder(), tracker, errors=OneEvent(minified))
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, thread("a"))
    assert deps.log[-1].startswith("exit:")
    assert "source maps for release 1.4.2" in comments(tracker)
    assert not deps.recorder.saved  # type: ignore[attr-defined]  # no pack was built


async def test_the_error_source_being_down_is_evidence_failed_not_a_crash(tmp_path: Path) -> None:
    tracker = FakeTracker()
    deps = make_deps(tmp_path, MemoryRecorder(), tracker, errors=OneEvent(boom=True))
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, thread("a"))
    assert "Could not gather the evidence" in comments(tracker)


async def test_the_log_source_being_down_only_means_no_logs(tmp_path: Path) -> None:
    deps = make_deps(tmp_path, MemoryRecorder(), error_logs=BrokenLogs())
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, thread("a"))
    state = app.get_state(thread("a")).values
    pack = await deps.recorder.load(state["evidence_ref"])
    assert pack["logs"] == []
    assert pack["event"]["frames"]  # the rest of the pack is there


# --- duplicates --------------------------------------------------------------------------------


async def test_a_second_ticket_for_the_same_error_exits_with_the_first_ticket_key(
    tmp_path: Path,
) -> None:
    recorder, tracker = MemoryRecorder(), FakeTracker()
    first = build_graph(make_deps(mkdir(tmp_path / "a"), recorder, tracker), InMemorySaver())
    second = build_graph(make_deps(mkdir(tmp_path / "b"), recorder, tracker), InMemorySaver())
    await first.ainvoke({"ticket": ticket()}, thread("first"))  # SCRUM-101 parks at Gate 1
    await second.ainvoke({"ticket": ticket(key="SCRUM-102")}, thread("second"))

    assert "same error as SCRUM-101" in comments(tracker)
    assert [n for n, _ in await recorder.events("SCRUM-102")][-2:] == ["evidence", "exit"]
    assert len(recorder.saved) == 1  # only the first ticket got an evidence pack
    assert dict(await recorder.events("SCRUM-102"))["evidence"]["exit_reason"] == "duplicate"


async def test_the_first_ticket_records_its_signature_in_its_evidence_event(
    tmp_path: Path,
) -> None:
    recorder = MemoryRecorder()
    app = build_graph(make_deps(tmp_path, recorder), InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, thread("first"))
    assert dict(await recorder.events("SCRUM-101"))["evidence"]["signature"].endswith(":DEMO-1")


async def test_once_the_first_run_has_ended_the_same_error_is_worked_again(
    tmp_path: Path,
) -> None:
    recorder = MemoryRecorder()
    first = build_graph(make_deps(mkdir(tmp_path / "a"), recorder), InMemorySaver())
    second = build_graph(make_deps(mkdir(tmp_path / "b"), recorder), InMemorySaver())
    await first.ainvoke({"ticket": ticket()}, thread("first"))
    await first.ainvoke(Command(resume={"approve": False, "by": "sam"}), thread("first"))
    await second.ainvoke({"ticket": ticket(key="SCRUM-102")}, thread("second"))
    names = [n for n, _ in await recorder.events("SCRUM-102")]
    assert "root_cause" in names and "exit" not in names  # not a duplicate any more


async def test_a_ticket_is_never_a_duplicate_of_itself(tmp_path: Path) -> None:
    recorder = MemoryRecorder()
    app = build_graph(make_deps(tmp_path, recorder), InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, thread("first"))
    await recorder.start("SCRUM-101", "again", "r", "m")  # no-op: the run is still open
    assert (
        await recorder.find_active(
            dict(await recorder.events("SCRUM-101"))["evidence"]["signature"], "SCRUM-101"
        )
        is None
    )
