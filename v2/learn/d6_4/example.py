"""Tiny example: a graph that loops back from a gate, but only once.

Run: uv run python learn/d6_4/example.py
"""

from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict, total=False):
    again: bool
    revisions: int


def work(state: State) -> State:
    print(f"  work (revision {state.get('revisions', 0)})")
    return {"again": False}  # reset, or the router would send us back forever


def gate(state: State) -> State:
    answer = interrupt("approve or revise?")
    if answer == "revise" and not state.get("revisions"):
        return {"again": True, "revisions": 1}
    print(f"  gate: finished with {answer!r}")
    return {}


builder = StateGraph(State).add_node("work", work).add_node("gate", gate)
builder.add_edge(START, "work").add_edge("work", "gate")
builder.add_conditional_edges("gate", lambda s: "work" if s.get("again") else END, ["work", END])
app = builder.compile(checkpointer=InMemorySaver())
thread = {"configurable": {"thread_id": "T-1"}}

app.invoke({}, thread)
app.invoke(Command(resume="revise"), thread)
app.invoke(Command(resume="revise"), thread)  # the second time: no more loops
