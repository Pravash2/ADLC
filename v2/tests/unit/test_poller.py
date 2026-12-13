from decimal import Decimal

from adlc.core.config import load_config
from adlc.core.models import Ticket
from adlc.graph.poller import Intake, poll_once

CAPS = load_config().caps


def ticket(key: str, labels: list[str] | None = None) -> Ticket:
    return Ticket(key=key, summary="crash", status="ready-for-agent", labels=labels or [])


class StubTracker:
    def __init__(self, tickets: list[Ticket]) -> None:
        self._tickets = tickets

    async def search_ready(self) -> list[Ticket]:
        return self._tickets


def make(
    tickets: list[Ticket],
    *,
    active: int = 0,
    spent: str = "0",
    paused: bool = False,
) -> tuple[Intake, list[str]]:
    started: list[str] = []

    async def start(t: Ticket) -> None:
        started.append(t.key)

    async def count() -> int:
        return active + len(started)  # every run we start is busy

    async def spent_today() -> Decimal:
        return Decimal(spent)

    async def is_paused() -> bool:
        return paused

    intake = Intake(
        tracker=StubTracker(tickets),  # type: ignore[arg-type]
        caps=CAPS,
        picked_label="adlc-picked",
        start=start,
        active=count,
        spent_today=spent_today,
        paused=is_paused,
    )
    return intake, started


async def test_nothing_ready_starts_nothing() -> None:
    intake, started = make([])
    assert await poll_once(intake) == []
    assert started == []


async def test_third_ticket_waits_when_two_runs_are_allowed() -> None:
    intake, started = make([ticket("A-1"), ticket("A-2"), ticket("A-3")])
    assert await poll_once(intake) == ["A-1", "A-2"]
    assert started == ["A-1", "A-2"]


async def test_runs_already_busy_use_up_the_slots() -> None:
    intake, _ = make([ticket("A-1"), ticket("A-2")], active=1)
    assert await poll_once(intake) == ["A-1"]


async def test_an_already_picked_ticket_is_not_claimed_again() -> None:
    intake, _ = make([ticket("A-1", ["adlc-picked"]), ticket("A-2")])
    assert await poll_once(intake) == ["A-2"]


async def test_pause_stops_intake() -> None:
    intake, _ = make([ticket("A-1")], paused=True)
    assert await poll_once(intake) == []


async def test_day_cap_stops_intake() -> None:
    intake, _ = make([ticket("A-1")], spent="25")
    assert await poll_once(intake) == []
