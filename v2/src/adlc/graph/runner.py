"""Start, resume and look at runs. Thin on purpose: the graph does the work.

A run is one LangGraph thread, and its thread_id is the ticket key.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from langgraph.types import Command

from adlc.core.models import GateAnswer, Ticket


@dataclass(frozen=True)
class RunView:
    """What a person needs to know about a run, read from its saved state."""

    key: str
    waiting_on: str | None  # "rca", "merge", or None when the run is not waiting
    outcome: str | None  # "merged", "rejected", "rca_only", ... or None while running
    spent: Decimal = Decimal("0")  # USD spent so far, all stages together


def thread_config(key: str) -> Any:
    return {"configurable": {"thread_id": key}}


def gate_waiting(next_nodes: tuple[str, ...]) -> str | None:
    """Which gate is the run waiting at? `next_nodes` are the nodes that run next."""
    # TODO(pravash): return "rca" if "gate_rca" is in next_nodes, "merge" if "gate_merge"
    #   is, else None.
    #   — hint: `"gate_rca" in next_nodes` works on a tuple; the graph only waits at one gate
    if "gate_rca" in next_nodes:
        return "rca"
    elif "gate_merge" in next_nodes:
        return "merge"
    else:
        return None


async def view(graph: Any, key: str) -> RunView | None:
    """None means there is no run with this key."""
    snapshot = await graph.aget_state(thread_config(key))
    if not snapshot.values:
        return None
    return RunView(
        key=key,
        waiting_on=gate_waiting(snapshot.next),
        outcome=snapshot.values.get("outcome"),
        spent=sum((Decimal(v) for v in snapshot.values.get("spent", {}).values()), Decimal("0")),
    )


async def start(graph: Any, ticket: Ticket) -> RunView:
    """Run from the beginning until the first gate (or the end)."""
    await graph.ainvoke({"ticket": ticket.model_dump()}, thread_config(ticket.key))
    run = await view(graph, ticket.key)
    assert run is not None
    return run


async def resume(graph: Any, key: str, answer: GateAnswer) -> RunView:
    """Hand a human's answer to a waiting run. `answer` is already a checked GateAnswer, so a
    typo cannot reach the saved run (a bad value would be stored and replayed)."""
    await graph.ainvoke(Command(resume=answer.model_dump()), thread_config(key))
    run = await view(graph, key)
    assert run is not None
    return run


async def carry_on(graph: Any, key: str) -> RunView:
    """Continue a run that was cut off (crash, restart) from its last checkpoint.

    Input None means "no new input": the graph runs the nodes that were still to do. The node
    that was running when the process died runs again from its first line, which is safe
    because its outside writes go through `once`.
    """
    await graph.ainvoke(None, thread_config(key))
    run = await view(graph, key)
    assert run is not None
    return run
