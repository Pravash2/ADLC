"""The agent loop: ask the model, run the tools it asks for, show it the results, repeat.

    check deadline -> check budget -> llm.step() -> charge -> done? -> run tools -> append -> again

The loop is the only place that talks to the model during an agent stage (RCA now, the coding
agent in phase 6). It stops for exactly five reasons, named in StopReason. It never raises for
those: the caller gets a LoopResult and decides what to do (post a partial RCA, exit, ...).
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol

from adlc.core.config import Prices
from adlc.core.cost import (
    Budget,
    BudgetExceeded,
    Deadline,
    DeadlineExceeded,
    estimate_tokens,
    worst_case,
)
from adlc.llm.base import LLM
from adlc.llm.types import Message, ToolSpec, Usage


class StopReason(StrEnum):
    done = "done"  # the model gave a final answer (no tool calls)
    max_steps = "max_steps"
    budget = "budget"
    deadline = "deadline"
    context = "context"  # the next call would be longer than the context limit


class Tool(Protocol):
    """What the loop needs from a tool: its schema for the model, and a way to run it."""

    @property
    def spec(self) -> ToolSpec: ...  # a property, so a class-level attribute satisfies it too

    async def run(self, arguments: dict[str, Any]) -> str: ...


@dataclass
class LoopResult:
    stop: StopReason
    text: str = ""  # the final answer; empty unless stop == done
    messages: list[Message] = field(default_factory=list)  # the whole conversation so far
    steps: int = 0  # model calls made
    usage: Usage = field(default_factory=Usage)  # tokens used by those calls
    cost: Decimal = Decimal("0")  # what they cost


def sent_chars(system: str, messages: list[Message], tools: list[ToolSpec]) -> int:
    """How many characters one call sends. Only used for the worst-case price before the call."""
    schema = sum(len(json.dumps(t.parameters)) + len(t.description) for t in tools)
    return len(system) + schema + sum(len(m.content) for m in messages)


async def run_tool(tools: dict[str, Tool], name: str, arguments: dict[str, Any]) -> str:
    """Run one tool call. A mistake by the model (unknown tool, bad arguments) or a failing tool
    comes back as text starting with "error:", so the model can correct itself. It never raises.
    """
    tool = tools.get(name)
    if tool is None:
        return f"error: no tool called {name!r}. Available: {', '.join(sorted(tools))}"
    try:
        return await tool.run(arguments)
    except Exception as exc:  # noqa: BLE001  a tool failing must not kill the whole run
        return f"error: {type(exc).__name__}: {exc}"


async def run_loop(
    *,
    llm: LLM,
    key: str,  # names the call for the mock: "rca"
    stage: str,  # which budget line is charged: "rca" or "fix"
    system: str,
    messages: list[Message],  # the starting conversation; the loop does not change this list
    tools: list[Tool],
    prices: Prices,
    budget: Budget,  # charged in place: the caller saves budget.to_state() afterwards
    deadline: Deadline,
    max_steps: int,
    max_tokens: int,
    prepare: Callable[[list[Message]], list[Message]] | None = None,  # e.g. compaction (5.6)
    max_context_tokens: int | None = None,  # stop instead of sending a longer call
) -> LoopResult:

    by_name = {t.spec.name: t for t in tools}
    specs = [t.spec for t in tools]
    history = list(messages)
    result = LoopResult(stop=StopReason.max_steps, messages=history)

    for _ in range(max_steps):
        if prepare is not None:
            history[:] = prepare(history)  # in place: result.messages is this same list
        chars = sent_chars(system, history, specs)
        if max_context_tokens is not None and estimate_tokens(chars) > max_context_tokens:
            result.stop = StopReason.context
            return result
        try:
            deadline.check()
            budget.check(stage, worst_case(chars, max_tokens, prices))
        except DeadlineExceeded:
            result.stop = StopReason.deadline
            return result
        except BudgetExceeded:
            result.stop = StopReason.budget
            return result

        reply = await llm.step(key, system, history, specs, max_tokens)
        result.cost += budget.charge(stage, reply.usage, prices)
        result.usage += reply.usage
        result.steps += 1
        history.append(
            Message(
                role="assistant",
                content=reply.text,
                tool_calls=reply.tool_calls,
                provider_blocks=reply.blocks,
            )
        )

        if reply.done:
            result.stop = StopReason.done
            result.text = reply.text
            return result

        for tool_call in reply.tool_calls:
            output = await run_tool(by_name, tool_call.name, tool_call.arguments)
            history.append(Message(role="tool", tool_call_id=tool_call.id, content=output))

    return result
