"""How a finished graph run maps onto the run and work item rows."""

from adlc.core.enums import RunStatus, WorkItemStatus

# Outcomes where the harness itself broke or gave up. Every other way of ending (merged, a
# gate rejection, a hand-back to the team) is the harness doing its job: "succeeded".
FAILED_OUTCOMES = frozenset({"triage_failed", "evidence_failed", "could_not_fix", "push_refused"})
LIMIT_OUTCOMES = frozenset({"budget"})


def run_status_for(outcome: str) -> RunStatus:
    if outcome in LIMIT_OUTCOMES:
        return RunStatus.stopped_limit
    if outcome in FAILED_OUTCOMES:
        return RunStatus.failed
    return RunStatus.succeeded


def work_item_status_for(outcome: str) -> WorkItemStatus:
    return (
        WorkItemStatus.done
        if run_status_for(outcome) is RunStatus.succeeded
        else WorkItemStatus.failed
    )
