from decimal import Decimal
from typing import Any

import pytest
from langgraph.errors import GraphInterrupt

from adlc.core.config import load_config
from adlc.core.enums import RunStatus
from adlc.fakes import MemoryRecorder
from adlc.graph.state import Deps, State
from adlc.graph.trace import call_note, event_detail, traced
from adlc.llm.types import Usage

STATE: Any = {"ticket": {"key": "BUG-1", "summary": "s", "status": "x"}}


async def recorder_with_run() -> MemoryRecorder:
    rec = MemoryRecorder()
    await rec.start("BUG-1", "crash", "repo", "model")
    return rec


def deps_with(rec: MemoryRecorder) -> Deps:
    return Deps(config=load_config(), llms={}, recorder=rec)


# --- the small pure pieces ---------------------------------------------------------------


def test_the_call_note_has_the_model_the_four_token_counts_and_the_cost_as_text() -> None:
    usage = Usage(input=900, output=60, cache_read=5, cache_write=7)
    note = call_note("claude-haiku-5-5", usage, Decimal("0.00012"))
    assert note == {
        "model": "claude-haiku-5-5",
        "input_tokens": 900,
        "output_tokens": 60,
        "cache_write_tokens": 7,
        "cache_read_tokens": 5,
        "usd": "0.00012",
    }


def test_the_event_detail_has_the_time_the_call_and_how_the_node_decided() -> None:
    detail = event_detail(
        {"exit_reason": "needs_info", "spent": {"a": "1"}}, 1.23456, {"usd": "0.1"}
    )
    assert detail == {"seconds": 1.235, "usd": "0.1", "exit_reason": "needs_info"}


def test_the_event_detail_never_copies_the_rest_of_the_update() -> None:
    detail = event_detail({"triage": {"big": "x" * 1000}, "outcome": "merged"}, 0.0, None)
    assert detail == {"seconds": 0.0, "outcome": "merged"}


# --- the decorator ----------------------------------------------------------------------------


async def test_a_finished_node_writes_one_event_with_its_name() -> None:
    rec = await recorder_with_run()

    @traced("triage", deps_with(rec))
    async def triage(state: State) -> dict[str, Any]:
        return {"triage": {"service": "mobile-app"}}

    update = await triage(STATE)
    assert update == {"triage": {"service": "mobile-app"}}
    [(node, detail)] = await rec.events("BUG-1")
    assert node == "triage"
    assert detail["seconds"] >= 0


async def test_the_call_note_goes_into_the_event_and_not_into_the_state() -> None:
    rec = await recorder_with_run()
    note = {"model": "m", "input_tokens": 1, "output_tokens": 2, "usd": "0.5"}

    @traced("triage", deps_with(rec))
    async def triage(state: State) -> dict[str, Any]:
        return {"triage": {}, "call": note}

    update = await triage(STATE)
    assert "call" not in update  # the checkpoint never sees it
    [(_, detail)] = await rec.events("BUG-1")
    assert detail["model"] == "m" and detail["usd"] == "0.5"


async def test_a_node_that_raises_writes_no_event_and_the_error_goes_on() -> None:
    rec = await recorder_with_run()

    @traced("evidence", deps_with(rec))
    async def evidence(state: State) -> dict[str, Any]:
        raise RuntimeError("git is down")

    with pytest.raises(RuntimeError, match="git is down"):
        await evidence(STATE)
    assert await rec.events("BUG-1") == []


async def test_a_node_stopped_at_a_gate_writes_no_event() -> None:
    rec = await recorder_with_run()

    @traced("gate_rca", deps_with(rec))
    async def gate(state: State) -> dict[str, Any]:
        raise GraphInterrupt()

    with pytest.raises(GraphInterrupt):
        await gate(STATE)
    assert await rec.events("BUG-1") == []


async def test_an_outcome_closes_the_run_after_the_event_is_written() -> None:
    rec = await recorder_with_run()

    @traced("exit", deps_with(rec))
    async def leave(state: State) -> dict[str, Any]:
        return {"outcome": "budget"}

    await leave(STATE)
    assert [n for n, _ in await rec.events("BUG-1")] == ["exit"]
    assert rec.runs["BUG-1"] == [RunStatus.stopped_limit]


async def test_the_event_is_written_before_the_run_is_closed() -> None:
    order: list[str] = []

    class Spy(MemoryRecorder):
        async def event(self, ticket_key: str, node: str, detail: dict[str, Any]) -> None:
            order.append("event")
            await super().event(ticket_key, node, detail)

        async def finish(self, ticket_key: str, outcome: str) -> None:
            order.append("finish")
            await super().finish(ticket_key, outcome)

    spy = Spy()
    await spy.start("BUG-1", "crash", "repo", "model")

    @traced("exit", deps_with(spy))
    async def leave(state: State) -> dict[str, Any]:
        return {"outcome": "merged"}

    await leave(STATE)
    assert order == ["event", "finish"]


async def test_a_node_without_an_outcome_leaves_the_run_open() -> None:
    rec = await recorder_with_run()

    @traced("triage", deps_with(rec))
    async def triage(state: State) -> dict[str, Any]:
        return {}

    await triage(STATE)
    assert rec.runs["BUG-1"] == [RunStatus.running]


async def test_the_wrapper_keeps_the_name_of_the_node() -> None:
    @traced("triage", deps_with(MemoryRecorder()))
    async def triage(state: State) -> dict[str, Any]:
        """Sort the ticket."""
        return {}

    assert triage.__name__ == "triage"  # type: ignore[attr-defined]
    assert triage.__doc__ == "Sort the ticket."


async def test_an_event_for_a_ticket_with_no_run_is_an_error_not_a_silent_skip() -> None:
    @traced("triage", deps_with(MemoryRecorder()))
    async def triage(state: State) -> dict[str, Any]:
        return {}

    with pytest.raises(LookupError):
        await triage(STATE)
