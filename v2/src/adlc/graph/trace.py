"""One line in the log for every node that finishes (the events table, via the Recorder)."""

import functools
import time
from collections.abc import Callable, Coroutine
from decimal import Decimal
from typing import Any, Protocol

from adlc.core.cost import BudgetExceeded
from adlc.graph.state import Deps, State
from adlc.llm.types import Usage
from adlc.ports import WriteRefused


class Node(Protocol):
    """A graph node: an async function with a parameter called `state`. (A plain Callable type
    would not do: LangGraph's own type wants the parameter name, and a Protocol can say it.)"""

    def __call__(self, state: State) -> Coroutine[Any, Any, dict[str, Any]]: ...


def call_note(model: str, usage: Usage, usd: Decimal) -> dict[str, Any]:
    """What an LLM node reports about its model call. The node puts it in its update under
    the key "call"; `traced` takes it out, so it ends up in the event and never in the state."""
    return {
        "model": model,
        "input_tokens": usage.input,
        "output_tokens": usage.output,
        "cache_write_tokens": usage.cache_write,
        "cache_read_tokens": usage.cache_read,
        "usd": str(usd),
    }


def event_detail(
    update: dict[str, Any], seconds: float, call: dict[str, Any] | None
) -> dict[str, Any]:
    """The payload of the node's event: how long it took, the model call, and how it decided."""
    detail: dict[str, Any] = {"seconds": round(seconds, 3)}
    if call:
        detail |= call
    for key in (
        "exit_reason",
        "outcome",
        "signature",
        "rca_stop",
        "rca_dropped",
        "prompt_module",
        "revised_by",
        "drift_note",
        "attempt_result",
    ):
        if key in update:
            detail[key] = update[key]
    return detail


def traced(name: str, deps: Deps) -> Callable[[Node], Node]:
    """Wrap a node so that, when it finishes, its event is written and (if the update carries
    an "outcome") the run is closed. A node that raises, or stops at a gate, writes nothing:
    it has not finished. When a gate is resumed the node runs again and writes then."""

    def decorate(fn: Node) -> Node:
        @functools.wraps(fn)
        async def wrapper(state: State) -> dict[str, Any]:
            started = time.monotonic()
            try:
                update = await fn(state)
            except WriteRefused:  # the kill switch, noticed in the middle of a node
                update = {"exit_reason": "label_removed"}
            except BudgetExceeded:  # a cap hit somewhere that did not handle it itself
                update = {"exit_reason": "budget"}
            call = update.get("call")
            clean = {k: v for k, v in update.items() if k != "call"}
            key = state["ticket"]["key"]
            detail = event_detail(clean, time.monotonic() - started, call)
            await deps.recorder.event(key, name, detail)
            if "outcome" in clean:
                await deps.recorder.finish(key, clean["outcome"])
            return clean

        return wrapper

    return decorate
