from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from adlc.core.config import load_config
from adlc.fakes import FakeTracker, MemoryEffectLog
from adlc.graph.build import build_graph
from adlc.graph.effects import make_key, once
from adlc.graph.state import Deps

TICKET = {"key": "BUG-9", "summary": "crash", "status": "ready-for-agent"}
THREAD: Any = {"configurable": {"thread_id": "BUG-9"}}


def rca_comments(tracker: FakeTracker) -> list[tuple[str, str]]:
    return [c for c in tracker.comments if "root cause" in c[1]]


def test_make_key_names_the_write_exactly() -> None:
    assert make_key("BUG-1", "post_rca", "comment") == "BUG-1:post_rca:comment:0"
    assert make_key("BUG-1", "fix", "push", attempt=2) == "BUG-1:fix:push:2"


async def test_once_runs_the_first_time_and_skips_after() -> None:
    log, calls = MemoryEffectLog(), []

    async def do() -> None:
        calls.append(1)

    assert await once(log, "k", do) is True
    assert await once(log, "k", do) is False
    assert len(calls) == 1


async def test_once_does_not_record_a_key_when_the_action_fails() -> None:
    log = MemoryEffectLog()

    async def boom() -> None:
        raise RuntimeError("down")

    with pytest.raises(RuntimeError):
        await once(log, "k", boom)
    assert await log.seen("k") is False  # so the next run tries again


async def test_crash_after_posting_then_resume_leaves_exactly_one_comment() -> None:
    tracker = FakeTracker(fail_label="adlc-rca-ready")
    deps = Deps(config=load_config(), llms={}, tracker=tracker)
    app = build_graph(deps, InMemorySaver())

    with pytest.raises(RuntimeError):  # post_rca posts the comment, then the label call fails
        await app.ainvoke({"ticket": TICKET}, THREAD)
    assert len(rca_comments(tracker)) == 1
    assert app.get_state(THREAD).next == ("post_rca",)  # not saved, so it will run again

    await app.ainvoke(None, THREAD)  # resume: post_rca runs again from its first line
    assert len(rca_comments(tracker)) == 1  # still one
    assert ("BUG-9", "adlc-rca-ready") in tracker.labels
    assert app.get_state(THREAD).next == ("gate_rca",)
