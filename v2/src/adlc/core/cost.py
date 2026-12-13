"""Token usage -> USD, and the caps that stop a run before it overspends.

cost = (input*P_in + cache_write*P_cw + cache_read*P_cr + output*P_out) / 1,000,000
Money is Decimal, never float.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Self

from adlc.core.config import Caps, Prices
from adlc.llm.types import Usage

MTOK = Decimal(1_000_000)
ZERO = Decimal("0")


def cost_of(usage: Usage, prices: Prices) -> Decimal:
    # TODO(pravash): turn four token counts into dollars. Each count times its price,
    #   add them up, then divide by MTOK (prices are USD per 1,000,000 tokens).
    #   — hint: all four fields exist on both Usage and Prices, with the same names
    total = usage.input * prices.input
    total += usage.cache_read * prices.cache_read
    total += usage.cache_write * prices.cache_write
    total += usage.output * prices.output
    return total / MTOK


def estimate_tokens(chars: int) -> int:
    """Rough guess (4 characters a token). Used only for the before-the-call worst case."""
    return chars // 4 + 1


def worst_case(input_chars: int, max_tokens: int, prices: Prices) -> Decimal:
    """Most a call could cost: every input token fresh, every output token used."""
    return cost_of(Usage(input=estimate_tokens(input_chars), output=max_tokens), prices)


def format_usd(amount: Decimal) -> str:
    return f"${amount:.4f}"


class BudgetExceeded(Exception):
    def __init__(self, stage: str, limit: Decimal, would_be: Decimal) -> None:
        super().__init__(f"{stage}: {format_usd(would_be)} would pass the {format_usd(limit)} cap")
        self.stage = stage


@dataclass
class Budget:
    """Spend per stage. Saved in the graph state as strings, so it survives a restart."""

    caps: Caps
    spent: dict[str, Decimal] = field(default_factory=dict)

    @classmethod
    def from_state(cls, caps: Caps, raw: dict[str, str] | None) -> Self:
        return cls(caps, {k: Decimal(v) for k, v in (raw or {}).items()})

    def to_state(self) -> dict[str, str]:
        return {k: str(v) for k, v in self.spent.items()}

    @property
    def total(self) -> Decimal:
        return sum(self.spent.values(), ZERO)

    def stage_cap(self, stage: str) -> Decimal:
        return {"rca": self.caps.rca_usd, "fix": self.caps.fix_usd}.get(stage, self.caps.run_usd)

    def check(self, stage: str, worst: Decimal) -> None:
        """Refuse a call that could push the stage or the whole run over its cap."""

        stage_next = self.spent.get(stage, ZERO) + worst
        if stage_next > self.stage_cap(stage):
            raise BudgetExceeded(stage, self.stage_cap(stage), stage_next)
        if self.total + worst > self.caps.run_usd:
            raise BudgetExceeded("run", self.caps.run_usd, self.total + worst)

    def charge(self, stage: str, usage: Usage, prices: Prices) -> Decimal:
        """Add what a finished call really cost to its stage. Return that amount."""

        amount = cost_of(usage, prices)
        self.spent[stage] = self.spent.get(stage, ZERO) + amount
        return amount


class DeadlineExceeded(Exception):
    def __init__(self, stage: str, minutes: int) -> None:
        super().__init__(f"{stage}: more than {minutes} minutes used")
        self.stage = stage


@dataclass
class Deadline:
    """A wall-clock limit for one stage. The clock can be swapped, so tests need no sleeping."""

    stage: str
    minutes: int
    clock: Callable[[], float] = time.monotonic
    started: float = field(init=False)

    def __post_init__(self) -> None:
        self.started = self.clock()

    def check(self) -> None:
        """Call before each model call. Raises once the time is used up."""
        if self.clock() - self.started > self.minutes * 60:
            raise DeadlineExceeded(self.stage, self.minutes)
