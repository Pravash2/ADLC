"""Do an outside write once, even if the node that asks for it runs again.

A resumed node runs again from its first line, so a plain "post a comment" would post twice.
once() checks a done list first and writes to it only after the action worked:

    seen?  -> yes: skip.   no: do the action, then record the key.

If the process dies between "do" and "record", the next run repeats that one action. The
done list shrinks the double-post window to that gap; it cannot close it fully.
"""

from collections.abc import Awaitable, Callable
from typing import Protocol


class EffectLog(Protocol):
    """The done list. In production: rows in the events table. In tests: a set."""

    async def seen(self, key: str) -> bool: ...

    async def record(self, key: str) -> None: ...


def make_key(thread: str, node: str, action: str, attempt: int = 0) -> str:
    """One write, named exactly: ticket, node, what it does, which attempt."""
    # TODO(pravash): return the four parts joined with ":", like "BUG-1:post_rca:comment:0".
    #   — hint: an f-string, or ":".join(...) with the attempt turned into text
    return f"{thread}:{node}:{action}:{attempt}"


async def once(log: EffectLog, key: str, do: Callable[[], Awaitable[None]]) -> bool:
    """Run `do` unless `key` is already on the done list. True means it ran now."""
    # TODO(pravash): the three steps, in this order:
    #   1. if await log.seen(key): return False
    #   2. await do()
    #   3. await log.record(key), then return True
    #   Do NOT record before doing: if `do` fails, the key must stay off the list.
    if await log.seen(key):
        return False
    await do()
    await log.record(key)
    return True
