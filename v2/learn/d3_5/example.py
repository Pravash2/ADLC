import asyncio
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph


class S(TypedDict, total=False):
    log: list[str]


crashes = {"left": 1}  # node b crashes once, like a process dying


async def a(state: S) -> S:
    print("a ran")
    return {"log": ["a"]}


async def b(state: S) -> S:
    if crashes["left"]:
        crashes["left"] -= 1
        raise RuntimeError("process died")
    print("b ran")
    return {"log": [*state["log"], "b"]}


g = StateGraph(S)
g.add_node("a", a)
g.add_node("b", b)
g.add_edge(START, "a")
g.add_edge("a", "b")
g.add_edge("b", END)
app = g.compile(checkpointer=InMemorySaver())
cfg = {"configurable": {"thread_id": "T-1"}}


async def main() -> None:
    try:
        await app.ainvoke({"log": []}, cfg)
    except RuntimeError:
        pass
    print("next after the crash:", app.get_state(cfg).next)  # what is left to do
    await app.ainvoke(None, cfg)  # None = "carry on from the last checkpoint"
    print("final:", app.get_state(cfg).values, "next:", app.get_state(cfg).next)


asyncio.run(main())
