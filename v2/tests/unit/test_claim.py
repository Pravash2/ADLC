from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from adlc.core.config import load_config
from adlc.fakes import FakeTracker
from adlc.graph.build import build_graph
from adlc.graph.state import Deps

TICKET = {"key": "BUG-5", "summary": "crash", "status": "ready-for-agent"}
THREAD: Any = {"configurable": {"thread_id": "BUG-5"}}


def make() -> tuple[Any, Deps, FakeTracker]:
    tracker = FakeTracker()
    deps = Deps(config=load_config(), llms={}, tracker=tracker)
    return build_graph(deps, InMemorySaver()), deps, tracker


async def test_claim_labels_the_ticket_picked_and_says_so() -> None:
    app, deps, tracker = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    assert ("BUG-5", deps.config.labels.picked) in tracker.labels
    assert any(key == "BUG-5" and "picked" in body for key, body in tracker.comments)


async def test_claim_runs_first() -> None:
    app, deps, _ = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    assert deps.log[0] == "claim"


async def test_claim_twice_posts_once() -> None:
    app, deps, tracker = make()
    await app.ainvoke({"ticket": TICKET}, THREAD)
    # the same ticket on a fresh thread, with the same done list
    other: Any = {"configurable": {"thread_id": "BUG-5-again"}}
    await app.ainvoke({"ticket": TICKET}, other)
    picked = [x for x in tracker.labels if x[1] == deps.config.labels.picked]
    claim_comments = [c for c in tracker.comments if "picked" in c[1]]
    assert len(picked) == 1
    assert len(claim_comments) == 1
