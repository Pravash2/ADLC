import asyncio
from typing import Any

# A fake "model": first it asks for a tool, then it gives the answer.
script: list[dict[str, Any]] = [
    {"tool": "add", "args": {"a": 2, "b": 3}},
    {"answer": "the sum is 5"},
]


async def fake_model(history: list[str]) -> dict[str, Any]:
    return script[len([h for h in history if h.startswith("model")])]


async def main() -> None:
    history: list[str] = []
    for step in range(5):  # the cap: a loop that cannot end is a bug and a bill
        reply = await fake_model(history)
        history.append(f"model: {reply}")
        if "answer" in reply:  # no tool wanted: this is the final answer
            print("done after", step + 1, "steps:", reply["answer"])
            return
        result = reply["args"]["a"] + reply["args"]["b"]  # run the tool ourselves
        history.append(f"tool: {result}")  # and show the model what came back
    print("stopped: max steps")


asyncio.run(main())
