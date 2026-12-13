from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.core.config import load_config
from adlc.graph.build import build_graph, go
from adlc.graph.state import Deps

TICKET = {"key": "BUG-1", "summary": "crash", "status": "ready-for-agent"}
THREAD: Any = {"configurable": {"thread_id": "BUG-1"}}


def make(mode: str = "full") -> tuple[Any, Deps]:
    config = load_config().model_copy(update={"mode": mode})
    deps = Deps(config=config, llms={})
    return build_graph(deps, InMemorySaver()), deps


def test_go_goes_on_unless_the_run_is_exiting() -> None:
    assert go("evidence")({}) == "evidence"
    assert go("evidence")({"exit_reason": "needs_info"}) == "exit"


async def test_stops_at_gate_1_then_approve_stops_at_gate_2_then_merged_finishes() -> None:
    app, deps = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    assert app.get_state(THREAD).next == ("gate_rca",)
    assert "fix" not in deps.log

    await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), THREAD)
    assert app.get_state(THREAD).next == ("gate_merge",)
    assert "fix" in deps.log

    final = await app.ainvoke(Command(resume={"merged": True}), THREAD)
    assert final["outcome"] == "merged"
    assert app.get_state(THREAD).next == ()


async def test_reject_at_gate_1_ends_at_exit_without_fixing() -> None:
    app, deps = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    final = await app.ainvoke(Command(resume={"approve": False, "note": "wrong file"}), THREAD)
    assert final["outcome"] == "rejected"
    assert "fix" not in deps.log
    assert deps.log[-1].startswith("exit:")


async def test_closed_pr_ends_at_exit() -> None:
    app, _ = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    await app.ainvoke(Command(resume={"approve": True}), THREAD)
    final = await app.ainvoke(Command(resume={"merged": False}), THREAD)
    assert final["outcome"] == "pr_closed"


async def test_rca_only_posts_the_rca_and_never_reaches_fix() -> None:
    app, deps = make(mode="rca_only")
    final = await app.ainvoke({"ticket": TICKET}, THREAD)
    assert final["outcome"] == "rca_only"
    assert "post_rca" in deps.log
    assert "gate_rca" not in deps.log
    assert "fix" not in deps.log
    assert app.get_state(THREAD).next == ()
