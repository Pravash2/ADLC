"""Start and resume runs while telling intake about it.

Intake counts busy runs and today's spend from events (see db/intake_state.py). These two
functions write those events around runner.start and runner.resume, so the numbers stay true:

    start   -> run.started, (run happens), cost, then run.parked or run.finished
    resume  -> run.resumed, (run happens), cost, then run.parked or run.finished

Known gap: if the process dies in the middle of a run, the last event is still run.started and
the run looks busy forever. Restart recovery (step 3.5) closes that gap.
"""

from decimal import Decimal
from typing import Any

from adlc.core.models import GateAnswer, Ticket
from adlc.db.intake_state import (
    RUN_FINISHED,
    RUN_PARKED,
    RUN_RESUMED,
    RUN_STARTED,
    IntakeState,
)
from adlc.graph.runner import RunView, carry_on, resume, start, view


async def _settle(state: IntakeState, run: RunView, spent_before: Decimal) -> None:
    """The run stopped for now: charge what it spent, then say where it stopped."""
    spent_now = run.spent - spent_before
    if spent_now > 0:
        await state.record_cost(run.key, spent_now)
    await state.record_run(run.key, RUN_PARKED if run.waiting_on else RUN_FINISHED)


async def start_tracked(graph: Any, state: IntakeState, ticket: Ticket) -> RunView:
    await state.record_run(ticket.key, RUN_STARTED)
    run = await start(graph, ticket)
    await _settle(state, run, Decimal("0"))
    return run


async def resume_tracked(graph: Any, state: IntakeState, key: str, answer: GateAnswer) -> RunView:
    before = await view(graph, key)
    assert before is not None
    await state.record_run(key, RUN_RESUMED)
    run = await resume(graph, key, answer)
    await _settle(state, run, before.spent)
    return run


async def carry_on_tracked(graph: Any, state: IntakeState, key: str) -> RunView:
    """Recovery: continue a cut-off run, telling intake like start and resume do."""
    before = await view(graph, key)
    assert before is not None
    await state.record_run(key, RUN_RESUMED)
    run = await carry_on(graph, key)
    await _settle(state, run, before.spent)
    return run
