"""The harness state machine, with fake (stub) nodes.

    claim -> triage -> evidence -> root_cause -> post_rca -> gate_rca -> drift_check
          -> fix -> validate --(fail, tries left)--> fix
                             --(pass)--> open_pr -> gate_merge -> END
    any step --(clean exit)--> exit -> END

A node that posts something never also waits at a gate. On resume LangGraph runs the waiting
node again from the top, so the post would happen twice. That is why post_rca and gate_rca
are two nodes.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from adlc.core.cost import Budget, BudgetExceeded, worst_case
from adlc.core.enums import ArtifactKind, Decision, Gate
from adlc.core.models import (
    Attempt,
    EvidenceItem,
    EvidencePack,
    GateAnswer,
    RootCause,
    Ticket,
    Triage,
)
from adlc.evidence.builder import build_evidence_pack, report_pack
from adlc.evidence.git import GitError, GitHistory, resolve_base_sha
from adlc.evidence.signature import error_signature
from adlc.graph.effects import make_key, once
from adlc.graph.fix_node import judge_attempt, run_attempt
from adlc.graph.gates import MAX_HINT, approvers_for
from adlc.graph.pr_node import open_draft
from adlc.graph.rca_node import investigate
from adlc.graph.state import EXITS, Deps, State
from adlc.graph.trace import call_note, traced
from adlc.graph.triage import build_triage_request, triage_exit
from adlc.ports import SourceError, WriteRefused
from adlc.privacy.redact import redact_text
from adlc.rca.comment import format_rca, mention_line
from adlc.rca.drift import check_drift, target_head


def after_gate_rca(state: State) -> str:
    """Router: rejected or stale -> exit; revise -> investigate again; approved -> check the
    code has not moved, then fix."""
    if state.get("exit_reason"):
        return "exit"
    return "root_cause" if state.get("revise") else "drift_check"


def go(next_node: str) -> Callable[[State], str]:
    """Router: after a node, go to `next_node`, unless the run has decided to exit."""
    # TODO(pravash): return a function that takes the state and returns "exit" if the state
    #   has an "exit_reason", else next_node.
    #   — hint: a lambda is enough, and state.get("exit_reason") is None when missing
    return lambda state: "exit" if state.get("exit_reason") else next_node


def build_graph(
    deps: Deps, checkpointer: BaseCheckpointSaver[Any] | None = None
) -> CompiledStateGraph[State, None, State, State]:
    cfg = deps.config

    async def claim(state: State) -> dict[str, Any]:
        deps.log.append("claim")
        ticket = Ticket.model_validate(state["ticket"])
        key = ticket.key
        # the repo is not known before triage: take it from a service label, else "unassigned"
        service = next((svc for x in ticket.labels if (svc := cfg.find_service(x))), None)
        await deps.recorder.start(
            key,
            ticket.summary,
            service.repo if service else "unassigned",
            cfg.models["rca"].model,
        )
        await once(
            deps.effects,
            make_key(key, "claim", "label"),
            lambda: deps.tracker.add_label(key, cfg.labels.picked),
        )
        await once(
            deps.effects,
            make_key(key, "claim", "comment"),
            lambda: deps.tracker.comment(key, "ADLC picked this ticket up and is starting work."),
        )
        return {"spent": {}, "attempts": []}

    async def triage(state: State) -> dict[str, Any]:
        deps.log.append("triage")
        ticket = Ticket.model_validate(state["ticket"])
        llm = deps.llms.get("triage")
        if llm is None:
            # No model configured: the old stub. Goes away when every node is real.
            known = [x for x in ticket.labels if cfg.find_service(x)]
            service = known[0] if known else next(iter(cfg.services))
            stub = Triage(bug_class="code", service=service, can_handle=True, reason="stub triage")
            return {"triage": stub.model_dump()}

        model = cfg.models["triage"]
        request = build_triage_request(ticket, cfg.services)
        budget = Budget.from_state(cfg.caps, state.get("spent"))
        sent_chars = len(request.system) + sum(len(m.content) for m in request.messages)
        try:
            budget.check("triage", worst_case(sent_chars, model.max_tokens, model.prices))
        except BudgetExceeded:
            return {"exit_reason": "budget"}
        result = await llm.complete_json(
            "triage", request.system, request.messages, request.schema, model.max_tokens
        )
        paid = budget.charge("triage", result.usage, model.prices)  # the call happened: it is paid
        call = call_note(result.model, result.usage, paid)
        try:
            answer = Triage.model_validate(result.data)
        except ValidationError:
            return {
                "spent": budget.to_state(),
                "exit_reason": "triage_failed",
                "call": call,
            }
        update: dict[str, Any] = {
            "spent": budget.to_state(),
            "triage": answer.model_dump(),
            "call": call,
        }
        reason = triage_exit(answer, cfg.services)
        if reason is not None:
            update["exit_reason"] = reason
        return update

    async def evidence(state: State) -> dict[str, Any]:
        deps.log.append("evidence")
        ticket = Ticket.model_validate(state["ticket"])
        named = (state.get("triage") or {}).get("service", "")
        found = cfg.find_service(named)
        if found and found.accept_reports and not ticket.error_id:
            try:  # nothing crashed, so there is no release: work on the newest code
                head = await target_head(found.repo_path.expanduser(), found.target_branch)
            except GitError:
                return {"exit_reason": "evidence_failed"}
            saved = await deps.recorder.artifact(
                ticket.key,
                ArtifactKind.evidence_pack,
                report_pack(ticket, head, deps.clock()).model_dump(),
            )
            return {"evidence_ref": saved}
        if deps.errors is None or deps.error_logs is None:
            if "rca" in deps.llms:  # a real model must never be handed pretend evidence
                return {
                    "exit_reason": "needs_info",
                    "exit_detail": "No error source is set up, so the crash cannot be read.",
                }
            return {"evidence_ref": "stub-evidence"}  # no sources configured: the old stub
        service_name = Triage.model_validate(state["triage"]).service
        service = cfg.services[service_name]
        try:
            event = await deps.errors.get(ticket.error_id) if ticket.error_id else None
        except SourceError:
            return {"exit_reason": "evidence_failed"}
        if event is None:
            return {"exit_reason": "needs_info"}
        if not event.symbolicated:
            return {
                "exit_reason": "needs_info",
                "exit_detail": (
                    f"The crash frames are minified. Please upload the source maps for release "
                    f"{event.release or 'unknown'} to Sentry."
                ),
            }
        signature = error_signature(service_name, service.error_source.kind, event)
        if signature and (other := await deps.recorder.find_active(signature, ticket.key)):
            return {
                "exit_reason": "duplicate",
                "exit_detail": (f"It is the same error as {other}, which is already being worked."),
            }
        repo = service.repo_path.expanduser()
        try:
            base_sha = await resolve_base_sha(repo, event.release, service.release_tag_pattern)
            if base_sha is None:
                return {
                    "exit_reason": "needs_info",
                    "exit_detail": (f"Cannot find release {event.release!r} in the repository."),
                }
            try:
                logs = await deps.error_logs.logs_for(event)
            except SourceError:
                logs = []  # logs are extra evidence: the run goes on without them
            history = GitHistory(repo, service.release_tag_pattern)
            pack = await build_evidence_pack(event, logs, history, base_sha, deps.clock())
        except GitError:
            return {"exit_reason": "evidence_failed"}
        if pack.is_empty:
            return {"exit_reason": "needs_info"}
        saved = await deps.recorder.artifact(
            ticket.key, ArtifactKind.evidence_pack, pack.model_dump()
        )
        update: dict[str, Any] = {"evidence_ref": saved}
        if signature:
            update["signature"] = signature
        return update

    async def root_cause(state: State) -> dict[str, Any]:
        deps.log.append("root_cause")
        # "revise" is cleared here, or the router would send the next gate answer back again.
        real = state.get("evidence_ref") not in (None, "stub-evidence")
        if "rca" in deps.llms and real:
            return await investigate(deps, state) | {"revise": False}
        # No model, or the evidence node is still a stub: the old stub answer.
        rca = RootCause(
            summary="The stub says a missing key crashes the lookup.",
            evidence=[EvidenceItem(claim="get() can return None", file="app/lookup.py", line=12)],
            ruled_out=[],
            fix_plan="Use .get() with a default value.",
            files_to_change=["app/lookup.py"],
            confidence="high",
        )
        return {"rca": rca.model_dump(), "revise": False}

    async def post_rca(state: State) -> dict[str, Any]:
        deps.log.append("post_rca")
        key = Ticket.model_validate(state["ticket"]).key
        rca = RootCause.model_validate(state["rca"])
        service = state["triage"]["service"]
        body = format_rca(rca) + mention_line(approvers_for(cfg, service))
        await once(
            deps.effects,
            make_key(key, "post_rca", "comment", state.get("revisions", 0)),
            lambda: deps.tracker.comment(key, body),
        )
        await once(
            deps.effects,
            make_key(key, "post_rca", "label", state.get("revisions", 0)),
            lambda: deps.tracker.add_label(key, cfg.labels.rca_ready),
        )
        if cfg.mode_for(service) == "rca_only" or state["triage"].get("prompt_bug"):
            return {"exit_reason": "rca_only"}
        return {}

    async def gate_rca(state: State) -> dict[str, Any]:
        deps.log.append("gate_rca")
        answer = GateAnswer.model_validate(interrupt({"gate": "rca"}))
        if answer.removed:
            return {"exit_reason": "label_removed"}
        if answer.stale:
            return {"exit_reason": "stale_gate"}  # nobody decided, so nothing is recorded
        if answer.revise and not state.get("revisions"):
            return {
                "revise": True,
                "revisions": 1,
                "revised_by": answer.by,
                "hint": redact_text(answer.note)[:MAX_HINT],
            }
        decision = Decision.approved if answer.approve else Decision.rejected
        await deps.recorder.approval(
            state["ticket"]["key"],
            Gate.rca,
            decision,
            answer.by or "unknown",
            answer.note,
        )
        if not answer.approve:
            return {"decision": answer.model_dump(), "exit_reason": "rejected"}
        return {"decision": answer.model_dump()}

    async def drift_check(state: State) -> dict[str, Any]:
        deps.log.append("drift_check")
        if state.get("evidence_ref") in (None, "stub-evidence"):
            return {}  # the evidence node is still a stub: there is no release to compare with
        pack = EvidencePack.model_validate(await deps.recorder.load(state["evidence_ref"]))
        service = cfg.services[state["triage"]["service"]]
        rca = RootCause.model_validate(state["rca"])
        repo = service.repo_path.expanduser()
        try:
            result = await check_drift(repo, service.target_branch, pack.base_sha, rca)
        except GitError:
            return {"exit_reason": "evidence_failed"}
        if not result.holds:
            gone = ", ".join(result.gone)
            return {"exit_reason": "code_moved", "exit_detail": f"No longer there: {gone}"}
        update: dict[str, Any] = {"fix_base": result.head}
        if result.changed:
            update["drift_note"] = (
                f"{service.target_branch} changed {', '.join(result.changed)} since the "
                "release. The root cause still matches the code."
            )
        return update

    async def fix(state: State) -> dict[str, Any]:
        deps.log.append("fix")
        if deps.fixer is not None:
            return await run_attempt(deps, deps.fixer, state)
        attempt = Attempt(  # no fixer configured: the old stub
            number=len(state.get("attempts", [])) + 1,
            stopped="done",
            tests_passed=True,
            lint_passed=True,
            files_changed=["app/lookup.py"],
        )
        return {"attempts": [*state.get("attempts", []), attempt.model_dump()]}

    async def validate(state: State) -> dict[str, Any]:
        deps.log.append("validate")
        if deps.fixer is not None:
            return await judge_attempt(deps, deps.fixer, state)
        last = Attempt.model_validate(state["attempts"][-1])
        if last.passed:
            return {"next": "open_pr"}
        if last.number >= cfg.caps.fix_attempts:
            return {"exit_reason": "could_not_fix"}
        return {"next": "fix"}

    async def open_pr(state: State) -> dict[str, Any]:
        deps.log.append("open_pr")
        if deps.prs is not None and state.get("patch"):
            return await open_draft(deps, deps.prs, state)
        # The stub, when there is no PR adapter or no real patch.
        # Reviewers are only written down here; the real PR step asks GitHub for them.
        reviewers = approvers_for(cfg, state["triage"]["service"])
        pr = {"branch": "adlc/stub", "title": "stub", "url": "stub", "draft": True}
        if note := state.get("drift_note"):
            pr["note"] = note
        return {"pr": pr | {"reviewers": reviewers}}

    async def gate_merge(state: State) -> dict[str, Any]:
        deps.log.append("gate_merge")
        # Gate 2 only records what the human did. The agent never merges.
        answer = GateAnswer.model_validate(interrupt({"gate": "merge"}))
        if answer.removed:
            return {"exit_reason": "label_removed"}
        if answer.stale:
            return {"exit_reason": "stale_gate"}
        await deps.recorder.approval(
            state["ticket"]["key"],
            Gate.merge,
            Decision.approved if answer.merged else Decision.rejected,
            answer.by or "unknown",
            answer.note,
        )
        if not answer.merged:
            return {"decision": answer.model_dump(), "exit_reason": "pr_closed"}
        key = Ticket.model_validate(state["ticket"]).key
        try:  # the merge happened: a ticket we may no longer write to must not hide that
            await once(
                deps.effects,
                make_key(key, "gate_merge", "done"),
                lambda: deps.tracker.transition(key, cfg.tracker.done_status),
            )
        except WriteRefused:
            deps.log.append("merged, but the ticket may not be written to")
        if deps.memory is not None:
            try:  # memory is a bonus: failing to write it must not undo a merge
                await deps.memory.remember(
                    state["triage"]["service"],
                    key,
                    state.get("signature", ""),
                    RootCause.model_validate(state["rca"]),
                    state.get("pr", {}).get("url", ""),
                )
            except Exception as error:  # noqa: BLE001
                deps.log.append(f"memory not written: {type(error).__name__}")
        return {"decision": answer.model_dump(), "outcome": "merged"}

    async def exit_node(state: State) -> dict[str, Any]:
        reason = state.get("exit_reason", "unknown")
        message = EXITS.get(reason, reason)
        if detail := state.get("exit_detail"):
            message = f"{message} {redact_text(detail)[:200]}"
        deps.log.append(f"exit: {message}")
        key = Ticket.model_validate(state["ticket"]).key
        if reason == "label_removed":  # the kill switch: not one more write to the ticket
            return {"outcome": reason}
        writes: list[tuple[str, Callable[[], Awaitable[None]]]] = [
            ("comment", lambda: deps.tracker.comment(key, f"ADLC stopped here. {message}")),
            ("label", lambda: deps.tracker.add_label(key, cfg.labels.exited)),
            ("unpick", lambda: deps.tracker.remove_label(key, cfg.labels.picked)),
        ]
        try:
            for action, write in writes:
                await once(deps.effects, make_key(key, "exit", action), write)
        except WriteRefused:
            deps.log.append("exit: the ticket may not be written to")
        return {"outcome": reason}

    graph = StateGraph(State)
    for name, fn in [
        ("claim", claim),
        ("triage", triage),
        ("evidence", evidence),
        ("root_cause", root_cause),
        ("post_rca", post_rca),
        ("gate_rca", gate_rca),
        ("drift_check", drift_check),
        ("fix", fix),
        ("validate", validate),
        ("open_pr", open_pr),
        ("gate_merge", gate_merge),
        ("exit", exit_node),
    ]:
        graph.add_node(name, traced(name, deps)(fn))
    graph.add_edge(START, "claim")
    graph.add_conditional_edges("claim", go("triage"), ["triage", "exit"])
    graph.add_conditional_edges("triage", go("evidence"), ["evidence", "exit"])
    graph.add_conditional_edges("evidence", go("root_cause"), ["root_cause", "exit"])
    graph.add_conditional_edges("root_cause", go("post_rca"), ["post_rca", "exit"])
    graph.add_conditional_edges("post_rca", go("gate_rca"), ["gate_rca", "exit"])
    graph.add_conditional_edges("gate_rca", after_gate_rca, ["root_cause", "drift_check", "exit"])
    graph.add_conditional_edges("drift_check", go("fix"), ["fix", "exit"])
    graph.add_conditional_edges("fix", go("validate"), ["validate", "exit"])
    graph.add_conditional_edges(
        "validate",
        lambda s: "exit" if s.get("exit_reason") else s.get("next", "fix"),
        ["fix", "open_pr", "exit"],
    )
    graph.add_conditional_edges("open_pr", go("gate_merge"), ["gate_merge", "exit"])
    graph.add_conditional_edges("gate_merge", go(END), [END, "exit"])
    graph.add_edge("exit", END)
    return graph.compile(checkpointer=checkpointer)
