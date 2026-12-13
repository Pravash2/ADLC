"""Intake rules: may the agent claim one more ticket right now?"""

from decimal import Decimal

from adlc.core.config import Caps


def can_claim(active: int, spent_today: Decimal, paused: bool, caps: Caps) -> str | None:
    """Return None if we may claim another ticket, else the reason we may not."""

    if paused:
        return "paused"
    if spent_today >= caps.day_usd:
        return "day cap reached"
    if active >= caps.max_concurrent_runs:
        return "too many active runs"
    return None
