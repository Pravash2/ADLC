"""Tiny example: turn "how the loop stopped" + "what the model said" into one decision.

Run: uv run python learn/d5_5/example.py
"""

import asyncio


async def settle(stop: str, text: str, ground) -> str:  # type: ignore[no-untyped-def]
    if stop != "done":  # the loop ran out of steps, money or time: there is no answer to check
        return f"no answer ({stop})"
    claims = text.split(",")  # pretend each comma-separated item is one claim
    kept = [c for c in claims if await ground(c)]  # the checker is passed in, like a callback
    return f"kept {len(kept)} of {len(claims)}"


def decide(result: str) -> str:
    if result.startswith("no answer (budget"):
        return "exit: budget"
    if result.startswith("no answer"):
        return "exit: rca_failed"
    return "exit: low_confidence" if result.startswith("kept 0") or result.startswith("kept 1 ") else "gate 1"


async def real_file(claim: str) -> bool:
    return claim in {"a.ts", "b.ts"}


async def main() -> None:
    for stop, text in [("done", "a.ts,b.ts"), ("done", "a.ts,x.ts"), ("budget", ""), ("max_steps", "")]:
        result = await settle(stop, text, real_file)
        print(f"{stop:9} {text!r:14} -> {result:22} -> {decide(result)}")


asyncio.run(main())
