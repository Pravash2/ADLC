"""`adlc serve`: the long-running intake loop.

    take the runner lock (a second runner exits)
    every poll_seconds: poll_once() -> start a run for each ticket we may claim
    each run goes to its first gate and parks
    then poll_gates(): a Jira label from an approver resumes it (the CLI also works)
    once a day: delete what is past its retention window (see ops/retention.py)

Each run gets its own graph and its own TrackerGuard, so a run can only touch its own ticket.
"""

import asyncio
import signal
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from adlc.core.models import Ticket
from adlc.core.settings import load_settings
from adlc.db.effect_log import PostgresEffectLog
from adlc.db.lock import AlreadyRunning, runner_lock
from adlc.db.wake import listen_for_wake
from adlc.graph.gate_poller import GatePoll, poll_gates
from adlc.graph.lifecycle import start_tracked
from adlc.graph.poller import Intake, poll_once
from adlc.graph.recovery import recover
from adlc.llm.factory import ModelSetupError
from adlc.ops.retention import clean_up
from adlc.wiring import Harness, SetupError, open_harness


async def _sleep(interval: float, stop: asyncio.Event, wake: asyncio.Event | None) -> None:
    """Sleep up to `interval` seconds, but end early on Ctrl-C (`stop`) or a webhook (`wake`)."""
    tasks = [asyncio.create_task(stop.wait())]
    if wake is not None:
        tasks.append(asyncio.create_task(wake.wait()))
    try:
        await asyncio.wait(tasks, timeout=interval, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()


async def serve_loop(
    intake: Intake,
    interval: float,
    stop: asyncio.Event,
    max_polls: int | None = None,
    wake: asyncio.Event | None = None,
    gates: Callable[[], Awaitable[list[tuple[str, str]]]] | None = None,
) -> None:
    """Poll, sleep, repeat until `stop` is set (or `max_polls` polls are done, for tests)."""
    polls = 0
    while not stop.is_set():
        if wake is not None:
            wake.clear()  # before polling: a ring that arrives during the poll is kept
        try:
            claimed = await poll_once(intake)
            if claimed:
                print(f"claimed: {', '.join(claimed)}")
        except Exception as error:  # one bad poll (tracker down) must not kill the runner
            print(f"poll failed: {error!r}")
        if gates is not None:
            try:
                for key, result in await gates():
                    print(f"{key}: gate {result}")
            except Exception as error:
                print(f"gate poll failed: {error!r}")
        polls += 1
        if max_polls is not None and polls >= max_polls:
            return
        await _sleep(interval, stop, wake)


def daily_cleaner(harness: Harness) -> Callable[[], Awaitable[None]]:
    """Run the retention job at most once a day, from inside the loop."""
    last: list[datetime] = []

    async def clean() -> None:
        now = datetime.now(UTC)
        if last and now - last[0] < timedelta(days=1):
            return
        done = await clean_up(harness.sessions, harness.org_id, harness.saver, now)
        last[:] = [now]
        if any(vars(done).values()):
            print(f"cleaned up: {done}")

    return clean


def make_intake(harness: Harness) -> Intake:
    """What claims new tickets. `serve` and the dashboard's Sync button share it."""
    config, state, tracker = harness.config, harness.state, harness.tracker
    assert tracker is not None

    async def start(ticket: Ticket) -> None:
        run = await start_tracked(harness.graph_for(ticket.key), state, ticket)
        print(f"{ticket.key}: {'waiting at ' + run.waiting_on if run.waiting_on else 'done'}")

    return Intake(
        tracker=tracker,
        caps=config.caps,
        picked_label=config.labels.picked,
        exited_label=config.labels.exited,
        start=start,
        active=state.active,
        spent_today=state.spent_today,
        paused=state.paused,
    )


async def serve(
    url: str,
    tickets: Path | None,
    interval: float | None = None,
    max_polls: int | None = None,
) -> int:
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGINT, stop.set)
    try:
        async with open_harness(url, load_settings(), tickets) as harness:
            return await run_runner(url, harness, stop, interval, max_polls)
    except (SetupError, ModelSetupError) as error:
        print(error)
        return 1
    except AlreadyRunning:
        print("another runner is already running, so this one exits")
        return 1
    finally:
        asyncio.get_running_loop().remove_signal_handler(signal.SIGINT)


async def run_runner(
    url: str,
    harness: Harness,
    stop: asyncio.Event,
    interval: float | None,
    max_polls: int | None,
) -> int:
    config, state, tracker = harness.config, harness.state, harness.tracker
    wait = config.tracker.poll_seconds if interval is None else interval
    if tracker is None:
        raise SetupError(
            "set JIRA_URL and JIRA_EMAIL + JIRA_API_TOKEN (or JIRA_PAT) in .env, or pass --tickets"
        )
    if harness.is_jira:
        harness.check_ready_for_jira()
    wake = asyncio.Event()  # set by the webhook doorbell
    async with runner_lock(harness.engine), listen_for_wake(url, wake):
        intake = make_intake(harness)
        gates = GatePoll(
            config=config,
            tracker=tracker,
            writer=harness.writer,
            parked=state.parked_tickets,
            waiting=harness.waiting,
            resume=harness.resume,
            parked_since=state.parked_since,
            prs=harness.watcher,
            effects=PostgresEffectLog(harness.sessions, harness.org_id),
        )
        clean = daily_cleaner(harness)

        async def look() -> list[tuple[str, str]]:
            await clean()
            return await poll_gates(gates)

        for key, action in await recover(state, harness.graph_for, tracker.get):
            print(f"recovered {key}: {action}")
        print(f"serving: polling every {wait} s, Ctrl-C to stop")
        await serve_loop(intake, wait, stop, max_polls, wake, look)
    return 0
