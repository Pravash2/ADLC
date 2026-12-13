from decimal import Decimal
from typing import Any

import pytest

from adlc.agent.loop import LoopResult, StopReason, Tool, run_loop, run_tool, sent_chars
from adlc.core.config import Caps, Prices
from adlc.core.cost import Budget, Deadline
from adlc.llm.mock import MockLLM
from adlc.llm.types import Message, ToolSpec, Usage

PRICES = Prices(input=Decimal("2.00"), output=Decimal("10.00"))  # $ per 1M tokens
CAPS = Caps(
    rca_steps=15,
    rca_usd=Decimal("0.60"),
    rca_minutes=10,
    fix_steps=25,
    fix_attempts=3,
    fix_usd=Decimal("1.40"),
    fix_minutes=20,
    run_usd=Decimal("2.05"),
    day_usd=Decimal("25"),
    max_concurrent_runs=3,
)
USAGE = {"input": 1000, "output": 100}  # = $0.003 a call
PER_CALL = Decimal("0.003")


class EchoTool:
    spec = ToolSpec(name="echo", description="Repeat the text.", parameters={"type": "object"})

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def run(self, arguments: dict[str, Any]) -> str:
        self.calls.append(arguments)
        return f"echo: {arguments.get('text')}"


class BrokenTool:
    spec = ToolSpec(name="broken", description="Always fails.", parameters={"type": "object"})

    async def run(self, arguments: dict[str, Any]) -> str:
        raise ValueError("disk on fire")


def call(name: str = "echo", **arguments: Any) -> dict[str, Any]:
    return {"name": name, "arguments": arguments}


def step(*calls: dict[str, Any], text: str = "") -> dict[str, Any]:
    return {"tool_calls": list(calls), "text": text, "usage": USAGE}


def llm_with(*responses: dict[str, Any]) -> MockLLM:
    return MockLLM({"rca": list(responses)}, "mock-model")


async def go(
    llm: MockLLM,
    tools: list[Tool] | None = None,
    *,
    max_steps: int = 5,
    budget: Budget | None = None,
    deadline: Deadline | None = None,
    start: list[Message] | None = None,
) -> LoopResult:
    return await run_loop(
        llm=llm,
        key="rca",
        stage="rca",
        system="You are an RCA agent.",
        messages=start or [Message(role="user", content="why does it crash?")],
        tools=tools if tools is not None else [EchoTool()],
        prices=PRICES,
        budget=budget or Budget(CAPS),
        deadline=deadline or Deadline("rca", 10),
        max_steps=max_steps,
        max_tokens=4000,
    )


# --- the happy path ---------------------------------------------------------------------------


async def test_a_tool_call_then_a_final_answer() -> None:
    tool = EchoTool()
    llm = llm_with(step(call(text="hi")), step(text="the cause is X"))
    result = await go(llm, [tool])
    assert result.stop is StopReason.done
    assert result.text == "the cause is X"
    assert result.steps == 2
    assert tool.calls == [{"text": "hi"}]


async def test_the_conversation_has_every_turn_in_order_with_matching_ids() -> None:
    llm = llm_with(step(call(text="hi")), step(text="done"))
    result = await go(llm)
    roles = [m.role for m in result.messages]
    assert roles == ["user", "assistant", "tool", "assistant"]
    asked = result.messages[1].tool_calls[0]
    assert result.messages[2].tool_call_id == asked.id
    assert result.messages[2].content == "echo: hi"
    assert result.messages[3].content == "done"


async def test_an_answer_with_no_tools_at_all_stops_after_one_step() -> None:
    result = await go(llm_with(step(text="already known")))
    assert (result.stop, result.steps, result.text) == (StopReason.done, 1, "already known")


async def test_several_tool_calls_in_one_turn_each_get_one_result() -> None:
    llm = llm_with(step(call(text="a"), call(text="b")), step(text="ok"))
    result = await go(llm)
    tool_msgs = [m for m in result.messages if m.role == "tool"]
    assert [m.content for m in tool_msgs] == ["echo: a", "echo: b"]
    ids = [c.id for c in result.messages[1].tool_calls]
    assert [m.tool_call_id for m in tool_msgs] == ids


async def test_the_starting_messages_list_is_not_changed() -> None:
    start = [Message(role="user", content="q")]
    await go(llm_with(step(text="a")), start=start)
    assert len(start) == 1


async def test_the_model_sees_the_whole_history_on_every_call() -> None:
    llm = llm_with(step(call(text="hi")), step(text="done"))
    await go(llm)
    assert [len(msgs) for _, msgs in llm.calls] == [1, 3]


# --- money ------------------------------------------------------------------------------------


async def test_every_call_is_charged_to_the_stage_and_totalled() -> None:
    budget = Budget(CAPS)
    result = await go(llm_with(step(call(text="x")), step(text="y")), budget=budget)
    assert budget.spent["rca"] == 2 * PER_CALL
    assert result.cost == 2 * PER_CALL
    assert result.usage == Usage(input=2000, output=200)


async def test_a_spend_already_in_the_budget_is_kept_and_added_to() -> None:
    budget = Budget.from_state(CAPS, {"triage": "0.01"})
    await go(llm_with(step(text="y")), budget=budget)
    assert budget.to_state() == {"triage": "0.01", "rca": "0.003"}


# --- the four ways to stop --------------------------------------------------------------------


async def test_max_steps_stops_a_model_that_never_finishes() -> None:
    tool = EchoTool()
    llm = llm_with(*[step(call(text=str(i))) for i in range(10)])
    result = await go(llm, [tool], max_steps=3)
    assert result.stop is StopReason.max_steps
    assert result.steps == 3
    assert result.text == ""
    assert len(tool.calls) == 3
    assert len(llm.calls) == 3  # the fourth call was never made


async def test_a_final_answer_on_the_last_allowed_step_still_counts_as_done() -> None:
    llm = llm_with(step(call(text="a")), step(call(text="b")), step(text="end"))
    result = await go(llm, max_steps=3)
    assert (result.stop, result.text) == (StopReason.done, "end")


async def test_zero_steps_makes_no_call() -> None:
    llm = llm_with(step(text="never"))
    result = await go(llm, max_steps=0)
    assert (result.stop, result.steps, llm.calls) == (StopReason.max_steps, 0, [])


async def test_the_budget_stops_the_loop_before_the_call_not_after() -> None:
    caps = CAPS.model_copy(update={"rca_usd": Decimal("0.004"), "run_usd": Decimal("2.05")})
    budget = Budget(caps)
    # a call costs $0.003, and its worst case (4000 output tokens = $0.04) is over the cap
    llm = llm_with(step(call(text="a")), step(text="b"))
    result = await go(llm, budget=budget)
    assert result.stop is StopReason.budget
    assert llm.calls == []  # nothing was sent: the check came first
    assert budget.spent == {}


async def test_the_budget_stops_in_the_middle_when_the_money_runs_low() -> None:
    # a worst case is about $0.0401: it fits once, but not on top of the $0.003 already spent
    caps = CAPS.model_copy(update={"rca_usd": Decimal("0.0425"), "run_usd": Decimal("2.05")})
    budget = Budget(caps)
    llm = llm_with(step(call(text="a")), step(text="b"))
    result = await go(llm, budget=budget)
    assert result.stop is StopReason.budget
    assert result.steps == 1
    assert len(llm.calls) == 1
    assert [m.role for m in result.messages] == ["user", "assistant", "tool"]  # work is kept


async def test_an_expired_deadline_stops_before_the_next_call() -> None:
    now = [0.0]
    deadline = Deadline("rca", 10, clock=lambda: now[0])

    class SlowTool(EchoTool):
        async def run(self, arguments: dict[str, Any]) -> str:
            now[0] += 11 * 60  # the tool takes eleven minutes
            return "slow"

    llm = llm_with(step(call(text="a")), step(text="b"))
    result = await go(llm, [SlowTool()], deadline=deadline)
    assert result.stop is StopReason.deadline
    assert result.steps == 1
    assert len(llm.calls) == 1


async def test_a_deadline_already_over_means_no_call_at_all() -> None:
    now = [0.0]
    deadline = Deadline("rca", 10, clock=lambda: now[0])
    now[0] = 601.0
    llm = llm_with(step(text="x"))
    result = await go(llm, deadline=deadline)
    assert (result.stop, llm.calls) == (StopReason.deadline, [])


# --- tools that fail --------------------------------------------------------------------------


async def test_a_tool_that_raises_gives_the_model_an_error_text_and_the_loop_goes_on() -> None:
    llm = llm_with(step(call("broken")), step(text="recovered"))
    result = await go(llm, [BrokenTool()])
    assert result.stop is StopReason.done
    assert result.messages[2].content == "error: ValueError: disk on fire"


async def test_an_unknown_tool_is_an_error_text_naming_the_real_ones() -> None:
    tools: dict[str, Tool] = {"echo": EchoTool()}
    out = await run_tool(tools, "rm_rf", {})
    assert out.startswith("error: no tool called 'rm_rf'")
    assert "echo" in out


async def test_run_tool_returns_the_tool_output_untouched() -> None:
    assert await run_tool({"echo": EchoTool()}, "echo", {"text": "a"}) == "echo: a"


# --- the helper -------------------------------------------------------------------------------


def test_sent_chars_counts_the_system_prompt_the_messages_and_the_tool_schemas() -> None:
    spec = ToolSpec(name="t", description="abcd", parameters={})
    plain = sent_chars("sys", [Message(role="user", content="12345")], [])
    assert plain == 3 + 5
    assert sent_chars("sys", [Message(role="user", content="12345")], [spec]) == plain + 4 + 2


@pytest.mark.parametrize("steps", [1, 2, 4])
async def test_steps_counts_model_calls(steps: int) -> None:
    llm = llm_with(*[step(call(text="x")) for _ in range(steps - 1)], step(text="end"))
    assert (await go(llm, max_steps=10)).steps == steps
