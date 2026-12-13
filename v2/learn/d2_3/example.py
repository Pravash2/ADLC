from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict, total=False):
    plan: str
    answer: str


def make_plan(state: State) -> dict[str, Any]:
    return {"plan": "rename the variable"}


def ask_human(state: State) -> dict[str, Any]:
    reply = interrupt({"question": f"okay to {state['plan']}"})
    return {"answer": reply}


g = StateGraph(State)
g.add_node("make_plan", make_plan)
g.add_node("ask_human", ask_human)

g.add_edge(START, "make_plan")
g.add_edge("make_plan", "ask_human")
g.add_edge("ask_human", END)

app = g.compile(checkpointer=InMemorySaver())

cfg: Any = {"configurable": {"thread_id": "T-1"}}

first = app.invoke({}, cfg)

print("paused with: ", first["__interrupt__"][0].value)
print("next node", app.get_state(cfg).next)
print("after resume", app.invoke(Command(resume="yes"), cfg))
