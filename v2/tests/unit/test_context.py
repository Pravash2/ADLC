from decimal import Decimal
from typing import Any

from adlc.agent.context import (
    COMPACTED,
    MAX_CONTEXT_TOKENS,
    compact,
    pack_messages,
    summarize,
    turn_tokens,
    turns_start,
)
from adlc.agent.loop import StopReason, run_loop
from adlc.core.config import Caps, Prices
from adlc.core.cost import Budget, Deadline
from adlc.core.models import ErrorEvent, EvidencePack, LogLine
from adlc.llm.mock import MockLLM
from adlc.llm.types import Message, ToolCall, ToolSpec

PRICES = Prices(input=Decimal("0.01"), output=Decimal("0.01"))
BIG_CAPS = Caps(
    rca_steps=40,
    rca_usd=Decimal("50"),
    rca_minutes=60,
    fix_steps=25,
    fix_attempts=3,
    fix_usd=Decimal("1.40"),
    fix_minutes=20,
    run_usd=Decimal("60"),
    day_usd=Decimal("100"),
    max_concurrent_runs=3,
)


def pack() -> EvidencePack:
    return EvidencePack(
        base_sha="a" * 40,
        event=ErrorEvent(error_id="1", title="t", first_seen="2026-12-08T09:58:00Z"),
        logs=[LogLine(ts="x", level="ERROR", message="lookup failed for q-42")],
    )


def turn(n: int, name: str, size: int, **arguments: Any) -> list[Message]:
    """One agent step: the assistant asks for a tool, the tool answers with `size` characters."""
    call = ToolCall(id=f"c{n}", name=name, arguments=arguments)
    return [
        Message(role="assistant", tool_calls=[call]),
        Message(role="tool", tool_call_id=f"c{n}", content="x" * size),
    ]


# --- layout ---------------------------------------------------------------------------------------


def test_the_pack_comes_first_with_the_cache_point_and_then_the_question() -> None:
    first, second = pack_messages(pack(), "why?")
    assert first.cache_point and not second.cache_point
    assert "lookup failed for q-42" in first.content and second.content == "why?"
    assert first.role == second.role == "user"


def test_the_pack_is_wrapped_as_outsider_text_and_redacted() -> None:
    dirty = pack().model_copy(update={"logs": [LogLine(ts="x", level="E", message="mail a@b.com")]})
    first = pack_messages(dirty, "why?", nonce="abc")[0].content
    assert "<untrusted" in first and "a@b.com" not in first


def test_turns_start_after_the_cache_point() -> None:
    messages = [*pack_messages(pack(), "q"), *turn(1, "search_code", 10)]
    assert turns_start(messages) == 1  # the question and the turns count as turns
    assert turns_start([Message(role="user", content="no pack")]) == 0


def test_turn_tokens_do_not_count_the_pack() -> None:
    small = [Message(role="user", content="x" * 400_000, cache_point=True)]
    assert turn_tokens(small) == 1
    assert turn_tokens([*small, Message(role="user", content="y" * 4000)]) == 1001


# --- compaction -----------------------------------------------------------------------------------


def history(count: int, size: int = 1000, name: str = "search_code") -> list[Message]:
    messages = pack_messages(pack(), "q")
    for n in range(count):
        messages += turn(n, name, size, query=f"q{n}")
    return messages


def tool_messages(messages: list[Message]) -> list[Message]:
    return [m for m in messages if m.role == "tool"]


def test_below_the_trigger_nothing_changes() -> None:
    before = history(5)
    assert compact(before, trigger=10_000) == before


def test_above_the_trigger_older_tool_results_become_two_line_summaries() -> None:
    result = compact(history(8), trigger=100, keep_recent=2)
    tools = tool_messages(result)
    assert all(m.content.startswith(COMPACTED) for m in tools[:-2])
    assert all(len(m.content.splitlines()) == 2 for m in tools[:-2])
    assert tools[-2].content == "x" * 1000 and tools[-1].content == "x" * 1000


def test_a_summary_names_the_call_and_the_size_but_never_the_content() -> None:
    text = "secret line\n" * 50
    out = summarize(
        Message(role="tool", tool_call_id="c", content=text),
        ToolCall(id="c", name="search_code", arguments={"pattern": "lookup"}),
    )
    assert "search_code(pattern='lookup')" in out and "600 chars, 51 lines" in out
    assert "secret" not in out


def test_long_arguments_are_cut() -> None:
    out = summarize(
        Message(role="tool", tool_call_id="c", content="x"),
        ToolCall(id="c", name="search_code", arguments={"pattern": "p" * 500}),
    )
    assert len(out.splitlines()[0]) < 250 and "..." in out


def test_read_file_results_are_always_summarized_even_the_newest() -> None:
    messages = history(3, name="read_file")
    result = compact(messages, trigger=100, keep_recent=10)
    assert all(m.content.startswith(COMPACTED) for m in tool_messages(result))
    assert "read it again" in tool_messages(result)[0].content


def test_other_tools_keep_the_newest_results_whole() -> None:
    result = compact(history(6), trigger=100, keep_recent=3)
    kept = [m for m in tool_messages(result) if not m.content.startswith(COMPACTED)]
    assert len(kept) == 3


def test_the_part_before_the_cache_point_is_never_touched() -> None:
    before = history(8)
    after = compact(before, trigger=100, keep_recent=1)
    assert after[:1] == before[:1] and after[0] is before[0]
    assert after[1] is before[1]  # the question is a turn, but it is not a tool result


def test_assistant_messages_and_their_tool_calls_are_kept() -> None:
    before = history(6)
    after = compact(before, trigger=100, keep_recent=1)
    assert [m for m in after if m.role == "assistant"] == [
        m for m in before if m.role == "assistant"
    ]


def test_compacting_twice_gives_the_same_result() -> None:
    once = compact(history(8), trigger=100, keep_recent=2)
    assert compact(once, trigger=100, keep_recent=2) == once


def test_the_input_messages_are_not_changed() -> None:
    before = history(8)
    snapshot = [m.model_copy() for m in before]
    compact(before, trigger=100, keep_recent=1)
    assert before == snapshot


def test_a_result_with_no_matching_call_is_still_summarized() -> None:
    messages = [
        *pack_messages(pack(), "q"),
        Message(role="tool", tool_call_id="?", content="y" * 900),
    ]
    result = compact(messages, trigger=10, keep_recent=0)
    assert result[-1].content.startswith(COMPACTED + "tool(")


def test_keep_recent_zero_summarizes_every_tool_result() -> None:
    result = compact(history(3), trigger=10, keep_recent=0)
    assert all(m.content.startswith(COMPACTED) for m in tool_messages(result))


# --- a long mock run ---------------------------------------------------------------------------


class BigTool:
    spec = ToolSpec(name="search_code", description="Search.", parameters={"type": "object"})

    async def run(self, arguments: dict[str, Any]) -> str:
        return "z" * 24_000  # about 6k tokens a call


def long_script(steps: int) -> list[dict[str, Any]]:
    usage = {"input": 100, "output": 10}
    calls = [
        {"tool_calls": [{"name": "search_code", "arguments": {"pattern": str(n)}}], "usage": usage}
        for n in range(steps)
    ]
    return [*calls, {"text": "final answer", "usage": usage}]


async def long_run(steps: int, limit: int | None = MAX_CONTEXT_TOKENS) -> tuple[Any, MockLLM]:
    llm = MockLLM({"rca": long_script(steps)}, "mock")
    result = await run_loop(
        llm=llm,
        key="rca",
        stage="rca",
        system="system prompt",
        messages=pack_messages(pack(), "q"),
        tools=[BigTool()],
        prices=PRICES,
        budget=Budget(BIG_CAPS),
        deadline=Deadline("rca", 60),
        max_steps=steps + 1,
        max_tokens=4096,
        prepare=compact,
        max_context_tokens=limit,
    )
    return result, llm


def sent_tokens(messages: list[Message]) -> int:
    return sum(len(m.content) for m in messages) // 4


async def test_a_long_run_stays_under_80k_tokens_a_call() -> None:
    result, llm = await long_run(30)
    assert result.stop == StopReason.done and result.steps == 31
    assert max(sent_tokens(msgs) for _, msgs in llm.calls) < MAX_CONTEXT_TOKENS
    assert any(m.content.startswith(COMPACTED) for _, msgs in llm.calls for m in msgs)


async def test_without_compaction_the_same_run_would_pass_the_limit() -> None:
    llm = MockLLM({"rca": long_script(30)}, "mock")
    result = await run_loop(
        llm=llm, key="rca", stage="rca", system="s", messages=pack_messages(pack(), "q"),
        tools=[BigTool()], prices=PRICES, budget=Budget(BIG_CAPS), deadline=Deadline("rca", 60),
        max_steps=31, max_tokens=4096, max_context_tokens=MAX_CONTEXT_TOKENS,
    )  # fmt: skip
    assert result.stop == StopReason.context  # stopped instead of sending 80k+ tokens


async def test_the_cached_prefix_is_byte_identical_on_every_step() -> None:
    _, llm = await long_run(30)
    prefixes = {tuple(m.model_dump_json() for m in msgs[:1]) for _, msgs in llm.calls}
    assert len(prefixes) == 1  # system prompt and tool schemas are loop constants
    questions = {msgs[1].model_dump_json() for _, msgs in llm.calls}
    assert len(questions) == 1


async def test_a_call_that_is_still_too_long_after_compaction_is_not_sent() -> None:
    result, llm = await long_run(5, limit=1000)
    # the first call fits; the 6k-token result makes the second too long, so it is never sent
    assert result.stop == StopReason.context and len(llm.calls) == 1 and result.steps == 1
