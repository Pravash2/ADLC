"""The body of the open_pr node: build the draft, hand it to the PR adapter, tell the ticket."""

from typing import Any

from adlc.adapters.prs.body import pr_body, pr_title
from adlc.adapters.prs.branch import branch_name
from adlc.core.enums import ArtifactKind
from adlc.core.models import Attempt, RootCause, Ticket
from adlc.graph.effects import make_key, once
from adlc.graph.gates import approvers_for
from adlc.graph.state import Deps, State
from adlc.ports import PRDraft, PRError, PullRequests
from adlc.privacy.redact import redact_text


def words_for_branch(summary: str) -> str:
    """Personal data must not end up in a branch name: redact, then drop the markers."""
    clean = redact_text(summary)
    return " ".join(w for w in clean.split() if "[REDACTED_" not in w)


async def open_draft(deps: Deps, prs: PullRequests, state: State) -> dict[str, Any]:
    ticket = Ticket.model_validate(state["ticket"])
    key = ticket.key
    rca = RootCause.model_validate(state["rca"])
    attempt = Attempt.model_validate(state["attempts"][-1])
    reviewers = approvers_for(deps.config, state["triage"]["service"])
    note = state.get("drift_note", "")
    draft = PRDraft(
        key=key,
        branch=branch_name(key, words_for_branch(ticket.summary)),
        title=pr_title(key, rca),
        body=pr_body(key, rca, attempt, state.get("spent", {}), reviewers, note),
        patch=state["patch"],
        service=state["triage"]["service"],
        base_sha=state.get("fix_base", ""),
    )
    try:
        pr = await prs.open(draft)
    except PRError as error:
        return {"exit_reason": "push_refused", "exit_detail": str(error)}
    await deps.recorder.artifact(key, ArtifactKind.pr, pr.model_dump() | {"body": draft.body})
    await once(
        deps.effects,
        make_key(key, "open_pr", "comment"),
        lambda: deps.tracker.comment(key, f"ADLC opened a draft fix for review: {pr.url}"),
    )
    await once(
        deps.effects,
        make_key(key, "open_pr", "label"),
        lambda: deps.tracker.add_label(key, deps.config.labels.pr_open),
    )
    extra = {"reviewers": reviewers} | ({"note": note} if note else {})
    return {"pr": pr.model_dump() | extra}
