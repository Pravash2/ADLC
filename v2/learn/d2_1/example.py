"""A Protocol plus a replaying fake, in 25 lines."""

import asyncio
from typing import Protocol


class Greeter(Protocol):
    async def greet(self, key: str) -> str: ...


class FakeGreeter:  # no "implements": matching the shape is enough
    def __init__(self, scripts: dict[str, list[str]]) -> None:
        self._scripts = scripts
        self._cursor: dict[str, int] = {}

    async def greet(self, key: str) -> str:
        n = self._cursor.get(key, 0)
        if n >= len(self._scripts[key]):
            raise RuntimeError(f"script {key!r} ran out")
        self._cursor[key] = n + 1
        return self._scripts[key][n]


async def main() -> None:
    g: Greeter = FakeGreeter({"a": ["one", "two"], "b": ["x"]})
    print(await g.greet("a"), await g.greet("b"), await g.greet("a"))
    await g.greet("b")  # runs out -> RuntimeError


asyncio.run(main())
