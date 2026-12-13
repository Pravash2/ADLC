"""Tiny example: when a paused graph resumes, the node runs AGAIN from its first line.

Run: uv run python learn/d6_1/example.py
"""

from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict, total=False):
    approved: bool


def gate(state: State) -> State:
    print("  before interrupt  <- an email sent here would be sent twice")
    answer = interrupt({"gate": "rca"})
    print("  after interrupt   <- side effects belong here: it runs once")
    return {"approved": answer}


builder = StateGraph(State).add_node("gate", gate)
app = builder.add_edge(START, "gate").add_edge("gate", END).compile(checkpointer=InMemorySaver())
thread = {"configurable": {"thread_id": "T-1"}}

print("first run:")
app.invoke({}, thread)
print("resume:")
print(app.invoke(Command(resume=True), thread))
