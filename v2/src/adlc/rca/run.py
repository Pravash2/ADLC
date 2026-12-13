"""Settle the RCA: turn how the loop stopped and what the model said into ONE grounded answer.

The agent loop ends in one of four ways (StopReason). Only "done" comes with an answer, and
that answer is still only text. Settling is the chain between that text and a decision:

    loop stopped -> parse (one retry) -> ground against the repo -> keep what checks out

Everything outside (the model call for the retry, the repo check) is passed in as a function, so
this module is pure logic and the tests need no model and no git.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from adlc.agent.loop import StopReason
from adlc.core.models import RootCause
from adlc.rca.answer import validated_rca
from adlc.rca.grounding import Grounding, apply_grounding


@dataclass(frozen=True)
class Settled:
    rca: RootCause | None  # the grounded RCA; None if nothing usable came out
    stop: StopReason  # how the loop stopped
    dropped: list[str] = field(default_factory=list)  # claims grounding removed, with reasons


def rca_exit(settled: Settled) -> str | None:
    """Which exit (a key of EXITS) the run takes after the RCA stage, or None to go on."""
    if settled.rca is None:
        return "budget" if settled.stop == StopReason.budget else "rca_failed"
    if settled.rca.confidence == "low":
        return "low_confidence"
    return None


async def settle_rca(
    stop: StopReason,
    text: str,
    retry: Callable[[str], Awaitable[str]],
    ground: Callable[[RootCause], Awaitable[Grounding]],
) -> Settled:
    """Parse and ground the model's final answer.

    `stop` and `text` come from the loop (text is empty unless stop is done). `retry` asks the
    model once more (see validated_rca). `ground` checks one RootCause against the repo and the
    evidence and returns a Grounding.

    Steps, and what each gives:
      - the loop did not finish (stop is not StopReason.done): there is no answer to check.
        Return Settled(None, stop). `retry` and `ground` are NOT called.
      - the answer is not a valid RootCause even after the retry: Settled(None, stop)
      - otherwise ground it, and keep only the claims that passed. Settled(<that RCA, or None if
        no claim passed>, stop, <the dropped reasons>)
    An error raised by `retry` or `ground` is not caught here.
    """
    if stop != StopReason.done:
        return Settled(None, stop)
    rca = await validated_rca(text, retry)
    if rca is None:
        return Settled(None, stop)
    grounding = await ground(rca)
    return Settled(apply_grounding(rca, grounding), stop, grounding.dropped)
