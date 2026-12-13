"""Who may answer a gate. Used by the CLI now, and by the Jira labels in step 6.2.

The check happens at the door, BEFORE the run is resumed: a value sent into a paused graph is
saved and replayed, so a refused answer must never get that far.
"""

from dataclasses import dataclass

from adlc.core.config import AdlcConfig
from adlc.core.models import LabelChange, TicketComment

MAX_HINT = 2000  # characters of a reviewer's comment that reach the agent
RCA_COMMENT = "ADLC root cause"  # how every RCA comment starts (see rca/comment.py)


def approvers_for(config: AdlcConfig, service: str) -> list[str]:
    """The service's own approvers, else the global list. Empty means: not configured yet."""
    found = config.find_service(service)
    return (found.approvers if found else []) or config.approvers


def why_not(by: str, approvers: list[str]) -> str | None:
    """Why this person may NOT answer the gate, or None if they may.

    # TODO(pravash): write it. Two rules, in this order:
    #   1. nobody named: `by` is empty (or only spaces) or is the default "cli" (any case)
    #        -> "say who you are: --by <your name>"
    #   2. `approvers` is not empty and `by` is not in it (ignore case and outer spaces)
    #        -> "<by> is not an approver for this service"   (<by> without outer spaces)
    #   otherwise None. An empty approvers list lets any NAMED person answer.
    #   — hint: name = by.strip(); name.lower() in {"", "cli"};
    #     {a.strip().lower() for a in approvers} builds a set to look the name up in
    """
    name = by.strip()
    if name.lower() in {"", "cli"}:
        return "say who you are: --by <your name>"
    if approvers and name.lower() not in {a.strip().lower() for a in approvers}:
        return f"{name} is not an approver for this service"
    return None


@dataclass(frozen=True)
class LabelDecision:
    approve: bool
    by: str  # who added the label
    revise: bool = False  # neither yes nor no: look again with a hint


def read_decision(
    history: list[LabelChange],
    ready: str,
    approved: str,
    rejected: str,
    revise: str = "",
) -> LabelDecision | None:
    """The Gate 1 answer the labels give now, or None if there is none yet.

    `history` is the ticket's label changes, oldest first. `ready` is the label the agent adds
    when it posts an RCA; `approved` and `rejected` are the two answer labels.

    # TODO(pravash): write it.
    #   - Only changes AFTER the last time `ready` was added count. A label put on before the
    #     person could have read this RCA is not an answer. `ready` never added -> None.
    #   - Replay those changes: "added" remembers who holds that label, "removed" forgets it.
    #   - If `rejected` is held -> LabelDecision(False, who). A "no" beats a "yes".
    #     else if `approved` is held -> LabelDecision(True, who); else None.
    #   — hint: look at learn/d6_2/example.py; change.label, change.action, change.by;
    #     for the "last time" loop over enumerate(history) and keep the newest index
    """
    asked = None
    for i, change in enumerate(history):
        if change.label == ready and change.action == "added":
            asked = i
    if asked is None:
        return None

    holders: dict[str, str] = {}
    for change in history[asked + 1 :]:
        if change.action == "added":
            holders[change.label] = change.by
        else:
            holders.pop(change.label, None)

    if rejected in holders:
        return LabelDecision(False, holders[rejected])
    if revise in holders:  # after "no", before "yes": a doubt beats an approval
        return LabelDecision(False, holders[revise], revise=True)
    if approved in holders:
        return LabelDecision(True, holders[approved])
    return None


def label_refusal(by: str, approvers: list[str], bot_user: str) -> str | None:
    """Why the person who added a label may NOT answer with it, or None if they may.

    # TODO(pravash): write it. Stricter than why_not, because anyone with Jira can add a label.
    #   In this order:
    #   1. `by` is the bot (ignore case and outer spaces)
    #        -> "the agent cannot approve its own work"
    #   2. `approvers` is empty -> "no approvers are configured, so a label cannot approve"
    #   3. otherwise whatever why_not(by, approvers) says
    #   — hint: by.strip().lower() == bot_user.strip().lower(); the last line is one `return`
    """

    if by.strip().lower() == bot_user.strip().lower():
        return "the agent cannot approve its own work"
    if not approvers:
        return "no approvers are configured, so a label cannot approve"
    return why_not(by, approvers)


def find_hint(comments: list[TicketComment], by: str, bot_user: str) -> str | None:
    """The reviewer's hint for another look, or None if they did not write one.

    `comments` are oldest first. `by` is who added the revise label.

    Only comments after the latest RCA comment count (one written by the bot that starts with
    RCA_COMMENT). Of those, the newest non-blank one written by `by`.
    """
    start = None
    for i, comment in enumerate(comments):
        from_bot = comment.by.strip().lower() == bot_user.strip().lower()
        if from_bot and comment.body.startswith(RCA_COMMENT):
            start = i
    if start is None:
        return None

    for comment in reversed(comments[start + 1 :]):
        if comment.by.strip().lower() == by.strip().lower() and comment.body.strip():
            return comment.body.strip()
    return None
