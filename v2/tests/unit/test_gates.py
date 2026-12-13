from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.core.config import load_config
from adlc.core.enums import Decision, Gate
from adlc.fakes import MemoryRecorder
from adlc.graph.build import build_graph
from adlc.graph.gates import approvers_for, why_not
from adlc.graph.state import Deps

TICKET = {"key": "BUG-1", "summary": "crash", "status": "ready-for-agent"}
THREAD: Any = {"configurable": {"thread_id": "BUG-1"}}
NAME_YOURSELF = "say who you are: --by <your name>"


# --- who may answer -------------------------------------------------------------------------


@pytest.mark.parametrize("by", ["", "   ", "cli", "CLI", " cli "])
def test_an_unnamed_person_may_not_answer(by: str) -> None:
    assert why_not(by, []) == NAME_YOURSELF
    assert why_not(by, ["sam"]) == NAME_YOURSELF  # rule 1 is checked first


def test_with_no_approver_list_any_named_person_may_answer() -> None:
    assert why_not("sam", []) is None


@pytest.mark.parametrize("by", ["sam", "SAM", " Sam "])
def test_a_listed_approver_may_answer_in_any_case_and_with_spaces(by: str) -> None:
    assert why_not(by, ["Sam", "priya"]) is None


def test_the_list_itself_may_have_spaces_and_capitals() -> None:
    assert why_not("sam", [" SAM "]) is None


def test_someone_not_on_the_list_is_refused_by_name() -> None:
    assert why_not("  mallory ", ["sam"]) == "mallory is not an approver for this service"


def test_a_part_of_a_name_is_not_enough() -> None:
    assert why_not("sa", ["sam"]) is not None
    assert why_not("sam smith", ["sam"]) is not None


def test_service_approvers_win_over_the_global_list() -> None:
    config = load_config().model_copy(update={"approvers": ["boss"]})
    assert approvers_for(config, "mobile-app") == ["boss"]  # the service list is empty
    service = config.services["mobile-app"].model_copy(update={"approvers": ["dev"]})
    config = config.model_copy(update={"services": config.services | {"mobile-app": service}})
    assert approvers_for(config, "mobile-app") == ["dev"]
    assert approvers_for(config, "no-such-service") == ["boss"]


# --- gate 1 writes the decision down -------------------------------------------------------------


def make() -> tuple[Any, MemoryRecorder]:
    recorder = MemoryRecorder()
    deps = Deps(config=load_config(), llms={}, recorder=recorder)
    return build_graph(deps, InMemorySaver()), recorder


def decisions(recorder: MemoryRecorder) -> list[tuple[Gate, Decision, str, str]]:
    return [(gate, *value) for (_, _, gate), value in recorder.approvals.items()]


async def test_nothing_is_written_while_the_run_is_only_waiting() -> None:
    app, recorder = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    assert decisions(recorder) == []


async def test_an_approval_records_who_and_what() -> None:
    app, recorder = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), THREAD)
    assert decisions(recorder) == [(Gate.rca, Decision.approved, "sam", "")]


async def test_a_rejection_records_the_note() -> None:
    app, recorder = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    answer = {"approve": False, "by": "priya", "note": "wrong file"}
    await app.ainvoke(Command(resume=answer), THREAD)
    assert decisions(recorder) == [(Gate.rca, Decision.rejected, "priya", "wrong file")]


async def test_an_answer_with_no_name_is_recorded_as_unknown() -> None:
    app, recorder = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    await app.ainvoke(Command(resume={"approve": True}), THREAD)
    assert decisions(recorder) == [(Gate.rca, Decision.approved, "unknown", "")]
