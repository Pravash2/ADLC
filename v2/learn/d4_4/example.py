import asyncio
import functools
from collections.abc import Awaitable, Callable
from typing import Any

Node = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]
events: list[dict[str, Any]] = []  # stands in for the events table


def traced(name: str) -> Callable[[Node], Node]:
    def decorate(fn: Node) -> Node:
        @functools.wraps(fn)  # keeps fn's own name and docs on the wrapper
        async def wrapper(state: dict[str, Any]) -> dict[str, Any]:
            update = await fn(state)  # if this raises, we never reach the next line
            events.append({"node": name, "keys": sorted(update)})
            return update

        return wrapper

    return decorate


@traced("triage")
async def triage(state: dict[str, Any]) -> dict[str, Any]:
    return {"triage": "code"}


@traced("evidence")
async def evidence(state: dict[str, Any]) -> dict[str, Any]:
    raise RuntimeError("git is down")


async def main() -> None:
    await triage({})
    try:
        await evidence({})
    except RuntimeError as error:
        print("raised:", error)
    print(events)


asyncio.run(main())
