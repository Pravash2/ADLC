"""Restart recovery: after the runner dies, carry on the runs it left half done.

A run whose latest event is run.started or run.resumed was cut off, because a clean stop
always writes run.parked or run.finished. `serve` holds the runner lock before it calls
`recover`, so no other runner can be working on those runs at the same moment.
"""

from collections.abc import Awaitable, Callable
from typing import Any, Literal

from adlc.core.models import Ticket
from adlc.db.intake_state import RUN_FINISHED, RUN_PARKED, IntakeState
from adlc.graph.lifecycle import carry_on_tracked, start_tracked
from adlc.graph.runner import RunView, view

Action = Literal["restart", "continue", "mark_parked", "mark_finished"]


def plan_recovery(run: RunView | None) -> Action:
    """What recovery must do for a run that intake thinks is busy, judged by its checkpoint."""
    if run is None:
        return "restart"  # it died before the graph saved anything: start it again
    if run.waiting_on is not None:
        return "mark_parked"  # it did reach a gate; only the run.parked event was lost
    if run.outcome is not None:
        return "mark_finished"  # it did finish; only the run.finished event was lost
    return "continue"  # cut off in the middle: carry on from the last checkpoint


async def recover(
    state: IntakeState,
    make_graph: Callable[[str], Any],
    get_ticket: Callable[[str], Awaitable[Ticket]],
) -> list[tuple[str, Action]]:
    """Fix every busy-looking run. Returns what was done for each, for the log."""
    done: list[tuple[str, Action]] = []
    for key in await state.busy_tickets():
        try:
            graph = make_graph(key)
            action = plan_recovery(await view(graph, key))
            if action == "restart":
                await start_tracked(graph, state, await get_ticket(key))
            elif action == "continue":
                await carry_on_tracked(graph, state, key)
            elif action == "mark_parked":
                await state.record_run(key, RUN_PARKED)
            else:
                await state.record_run(key, RUN_FINISHED)
        except Exception as error:  # one broken run must not stop the others
            print(f"recovery of {key} failed: {error!r} (will retry at the next start)")
            continue
        done.append((key, action))
    return done
