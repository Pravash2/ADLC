"""The intake poller: look for ready tickets and start a run for each one we may take."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal

from adlc.core.config import Caps
from adlc.core.intake import can_claim
from adlc.core.models import Ticket
from adlc.ports import Tracker


@dataclass
class Intake:
    """What one poll needs. Real code passes real things; tests pass tiny stand-ins."""

    tracker: Tracker
    caps: Caps
    picked_label: str
    start: Callable[[Ticket], Awaitable[None]]  # starts a run for this ticket
    active: Callable[[], Awaitable[int]]  # runs busy now (parked at a gate do not count)
    spent_today: Callable[[], Awaitable[Decimal]]
    paused: Callable[[], Awaitable[bool]]
    exited_label: str = ""  # a run already ended here: a person removes the label to try again


async def poll_once(intake: Intake) -> list[str]:
    """One look at the tracker. Returns the keys of the tickets we started."""
    claimed: list[str] = []
    for ticket in await intake.tracker.search_ready():
        if intake.picked_label in ticket.labels or intake.exited_label in ticket.labels:
            continue
        reason = can_claim(
            await intake.active(),
            await intake.spent_today(),
            await intake.paused(),
            intake.caps,
        )
        if reason is not None:
            break
        await intake.start(ticket)
        claimed.append(ticket.key)
    return claimed
