import asyncio
from decimal import Decimal

from adlc.core.config import load_config
from adlc.core.models import Ticket
from adlc.graph.poller import Intake
from adlc.serve import serve_loop


class FlakyTracker:
    """search_ready fails on the first call, then works."""

    def __init__(self) -> None:
        self.calls = 0

    async def search_ready(self) -> list[Ticket]:
        self.calls += 1
        if self.calls == 1:
            raise ConnectionError("tracker is down")
        return []


def intake_with(tracker: FlakyTracker) -> Intake:
    async def start(t: Ticket) -> None: ...

    async def zero() -> int:
        return 0

    async def nothing_spent() -> Decimal:
        return Decimal("0")

    async def not_paused() -> bool:
        return False

    return Intake(
        tracker=tracker,  # type: ignore[arg-type]
        caps=load_config().caps,
        picked_label="adlc-picked",
        start=start,
        active=zero,
        spent_today=nothing_spent,
        paused=not_paused,
    )


async def test_the_loop_polls_again_after_a_failed_poll() -> None:
    tracker = FlakyTracker()
    await serve_loop(intake_with(tracker), 0, asyncio.Event(), max_polls=3)
    assert tracker.calls == 3  # the first failure did not stop the loop


async def test_the_loop_stops_when_told_to() -> None:
    tracker = FlakyTracker()
    stop = asyncio.Event()
    stop.set()
    await serve_loop(intake_with(tracker), 0, stop)
    assert tracker.calls == 0


async def test_a_wake_up_cuts_the_sleep_short() -> None:
    tracker = FlakyTracker()
    wake = asyncio.Event()

    async def ring_soon() -> None:
        await asyncio.sleep(0.05)
        wake.set()

    ringer = asyncio.create_task(ring_soon())
    # a 60 s interval: without the wake-up this would take a minute, so the timeout would hit
    await asyncio.wait_for(
        serve_loop(intake_with(tracker), 60, asyncio.Event(), max_polls=2, wake=wake), timeout=5
    )
    await ringer
    assert tracker.calls == 2


async def test_a_ring_that_arrives_during_a_poll_is_not_lost() -> None:
    wake = asyncio.Event()

    class RingsDuringPoll(FlakyTracker):
        async def search_ready(self) -> list[Ticket]:
            self.calls += 1
            wake.set()  # the doorbell rings while we are busy polling
            return []

    tracker = RingsDuringPoll()
    await asyncio.wait_for(
        serve_loop(intake_with(tracker), 60, asyncio.Event(), max_polls=2, wake=wake), timeout=5
    )
    assert tracker.calls == 2


async def test_a_ring_wakes_the_loop_once_and_then_it_sleeps_again() -> None:
    wake = asyncio.Event()

    class RingsOnlyOnTheFirstPoll(FlakyTracker):
        async def search_ready(self) -> list[Ticket]:
            self.calls += 1
            if self.calls == 1:
                wake.set()
            return []

    tracker = RingsOnlyOnTheFirstPoll()
    started = asyncio.get_running_loop().time()
    await serve_loop(intake_with(tracker), 0.3, asyncio.Event(), max_polls=3, wake=wake)
    elapsed = asyncio.get_running_loop().time() - started
    # poll 1 rings -> poll 2 at once -> no ring -> a real 0.3 s sleep -> poll 3.
    # A wake flag that is never cleared would make every sleep return at once (a busy loop).
    assert tracker.calls == 3
    assert elapsed >= 0.25


async def test_every_round_also_looks_at_the_gates_and_a_gate_failure_is_survived() -> None:
    looks: list[int] = []

    async def gates() -> list[tuple[str, str]]:
        looks.append(1)
        raise RuntimeError("jira is down")

    await serve_loop(intake_with(FlakyTracker()), 0, asyncio.Event(), max_polls=3, gates=gates)
    assert len(looks) == 3
