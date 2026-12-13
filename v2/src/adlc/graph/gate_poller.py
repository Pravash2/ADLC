"""Look at the runs that are waiting at a gate: answer Gate 1 from Jira labels, and close the
ones nobody answers.

    for each parked ticket:
        intake label removed?    -> resume with "removed": the run closes, nothing is written
        at "merge", real PR?     -> merged or closed: resume. Still open: report CI once
        at "rca", labels answer? -> label_refusal(): not allowed, take the label off and say why
                                    otherwise resume, then take the answer and "ready" labels off
        no answer, either gate,
        waiting too long?        -> resume with "stale": the run exits with one comment

An answer is read before the age is checked, so a "yes" given in time still counts when the
runner was down for weeks.

Labels are taken off after use so that an old answer can never answer a later RCA, and a
refused label is taken off so that a real approver can add it again.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from adlc.core.config import AdlcConfig
from adlc.core.models import GateAnswer, PullRequest
from adlc.fakes import MemoryEffectLog
from adlc.graph.effects import EffectLog, make_key, once
from adlc.graph.gates import approvers_for, find_hint, label_refusal, read_decision
from adlc.ports import PRWatcher, TicketWriter, Tracker

NEEDS_HINT = (
    "ADLC needs a hint to look again: add a comment saying what to check, "
    "then add the label once more."
)


@dataclass
class Waiting:
    gate: str | None  # "rca", "merge" or None
    service: str  # from triage: it decides who may approve
    pr: PullRequest | None = None  # at "merge": the pull request being waited on


@dataclass
class GatePoll:
    """What one look needs. Real code passes real things; tests pass tiny stand-ins."""

    config: AdlcConfig
    tracker: Tracker  # for reads
    writer: Callable[[str], TicketWriter]  # the guarded writer of one ticket
    parked: Callable[[], Awaitable[list[str]]]
    waiting: Callable[[str], Awaitable[Waiting]]
    resume: Callable[[str, GateAnswer], Awaitable[None]]
    parked_since: Callable[[str], Awaitable[datetime | None]]
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)  # tests pass a fixed time
    prs: PRWatcher | None = None  # None: local mode, where `adlc merge` answers Gate 2
    effects: EffectLog = field(default_factory=MemoryEffectLog)  # so CI is reported once


async def answer_from_labels(poll: GatePoll, key: str, service: str) -> str | None:
    """Gate 1 by label: "approved", "rejected", "revised", "refused", or None for no answer."""
    labels, tracker_config = poll.config.labels, poll.config.tracker
    history = await poll.tracker.label_history(key)
    decision = read_decision(
        history, labels.rca_ready, labels.rca_approved, labels.rca_rejected, labels.rca_revise
    )
    if decision is None:
        return None
    label = labels.rca_approved if decision.approve else labels.rca_rejected
    if decision.revise:
        label = labels.rca_revise
    answer_labels = (labels.rca_approved, labels.rca_rejected, labels.rca_revise, labels.rca_ready)
    writer = poll.writer(key)
    approvers = approvers_for(poll.config, service)
    if problem := label_refusal(decision.by, approvers, tracker_config.bot_user):
        await writer.remove_label(key, label)
        await writer.comment(key, f"ADLC ignored the {label} label: {problem}.")
        return "refused"
    if decision.revise:
        comments = await poll.tracker.comment_history(key)
        hint = find_hint(comments, decision.by, tracker_config.bot_user)
        if hint is None:
            await writer.remove_label(key, label)
            await writer.comment(key, NEEDS_HINT)
            return "refused"
        for used in answer_labels:  # BEFORE resuming: the new RCA puts "ready" on again
            await writer.remove_label(key, used)
        await poll.resume(key, GateAnswer(revise=True, by=decision.by, note=hint))
        return "revised"
    await poll.resume(key, GateAnswer(approve=decision.approve, by=decision.by))
    for used in answer_labels:
        await writer.remove_label(key, used)
    return "approved" if decision.approve else "rejected"


async def waited_too_long(poll: GatePoll, key: str) -> bool:
    since = await poll.parked_since(key)
    limit = timedelta(days=poll.config.gate_timeout_days)
    return since is not None and poll.clock() - since > limit


async def answer_from_pr(poll: GatePoll, prs: PRWatcher, key: str, pr: PullRequest) -> str | None:
    """Gate 2 from GitHub: "merged", "closed", "ci passed", "ci failed", or None."""
    state = await prs.state(pr)
    if state.status != "open":
        merged = state.status == "merged"
        await poll.resume(key, GateAnswer(merged=merged, by=state.by or "github"))
        return state.status
    ci = await prs.checks(pr, state.sha)
    if ci.status == "pending":
        return None
    text = f"ADLC: CI passed on the draft fix. {pr.url}"
    if ci.status == "failed":  # reported for a person to look at: never retried by the agent
        names = ", ".join(ci.failed)[:300]
        text = f"ADLC: CI failed on the draft fix ({names}). A person needs to look. {pr.url}"
    told = await once(
        poll.effects,
        make_key(key, "ci", "ticket"),
        lambda: poll.writer(key).comment(key, text),
    )
    await once(poll.effects, make_key(key, "ci", "pr"), lambda: prs.comment(pr, text))
    return f"ci {ci.status}" if told else None


async def check_gate(poll: GatePoll, key: str) -> str | None:
    """Handle one parked ticket: what was done ("approved", "stale", ...), or None."""
    waiting = await poll.waiting(key)
    if waiting.gate is None:
        return None
    if poll.config.labels.intake not in (await poll.tracker.get(key)).labels:
        await poll.resume(key, GateAnswer(removed=True))  # the kill switch
        return "removed"
    result = None
    if waiting.gate == "rca":
        result = await answer_from_labels(poll, key, waiting.service)
    elif poll.prs is not None and waiting.pr is not None and waiting.pr.number is not None:
        result = await answer_from_pr(poll, poll.prs, key, waiting.pr)
    if result in (None, "refused", "ci passed", "ci failed") and await waited_too_long(poll, key):
        await poll.resume(key, GateAnswer(stale=True))
        return "stale"
    return result


async def poll_gates(poll: GatePoll) -> list[tuple[str, str]]:
    """One look at every parked ticket. One ticket failing does not stop the others."""
    done: list[tuple[str, str]] = []
    for key in await poll.parked():
        try:
            result = await check_gate(poll, key)
        except Exception as error:  # noqa: BLE001  e.g. Jira is down for this one request
            print(f"gate check failed for {key}: {error!r}")
            continue
        if result:
            done.append((key, result))
    return done
