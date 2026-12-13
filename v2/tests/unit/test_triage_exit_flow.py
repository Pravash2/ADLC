from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from adlc.adapters.tracker.file import scenario_tickets
from adlc.core.config import load_config
from adlc.fakes import FakeTracker
from adlc.graph.build import build_graph
from adlc.graph.state import EXITS, Deps
from adlc.llm.mock import MockLLM

SCENARIOS = Path(__file__).resolve().parents[2] / "fixtures/scenarios"
THREAD: Any = {"configurable": {"thread_id": "T-1"}}


async def run_scenario(name: str) -> tuple[dict[str, Any], Deps, FakeTracker]:
    ticket = scenario_tickets(SCENARIOS / name / "scenario.json")[0]
    llm = MockLLM.from_dir(SCENARIOS / name / "llm", "claude-haiku-5-5")
    tracker = FakeTracker()
    deps = Deps(config=load_config(), llms={"triage": llm}, tracker=tracker)  # type: ignore[arg-type]
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket.model_dump()}, THREAD)
    return dict(app.get_state(THREAD).values), deps, tracker


def exit_comments(tracker: FakeTracker) -> list[str]:
    return [body for _, body in tracker.comments if body.startswith("ADLC stopped here")]


async def test_a_handed_back_ticket_gets_a_comment_with_the_reason_and_the_exit_label() -> None:
    state, deps, tracker = await run_scenario("not-a-code-bug")
    key = state["ticket"]["key"]
    assert exit_comments(tracker) == [f"ADLC stopped here. {EXITS['not_code_bug']}"]
    assert (key, deps.config.labels.exited) in tracker.labels


async def test_a_native_crash_tells_the_human_it_is_native() -> None:
    _, _, tracker = await run_scenario("native-crash")
    assert "Swift" in exit_comments(tracker)[0]


async def test_a_run_that_does_not_stop_posts_no_exit_comment_and_no_exit_label() -> None:
    _, deps, tracker = await run_scenario("coverage-keyerror")
    assert exit_comments(tracker) == []
    assert not any(label == deps.config.labels.exited for _, label in tracker.labels)


async def test_a_prompt_bug_gets_the_rca_and_then_stops_without_a_fix() -> None:
    state, deps, tracker = await run_scenario("prompt-bug")
    assert state["outcome"] == "rca_only"
    assert "post_rca" in deps.log
    assert "fix" not in deps.log
    assert any(body.startswith("ADLC root cause") for _, body in tracker.comments)
    assert exit_comments(tracker) == [f"ADLC stopped here. {EXITS['rca_only']}"]


async def test_running_the_exit_again_does_not_post_twice() -> None:
    # same ticket, same done list, a fresh graph run (like a restart): the exit repeats
    state, deps, tracker = await run_scenario("not-a-code-bug")
    deps.llms["triage"] = MockLLM.from_dir(SCENARIOS / "not-a-code-bug/llm", "claude-haiku-5-5")
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": state["ticket"]}, {"configurable": {"thread_id": "T-2"}})
    assert len(exit_comments(tracker)) == 1
    assert [label for _, label in tracker.labels].count(deps.config.labels.exited) == 1
