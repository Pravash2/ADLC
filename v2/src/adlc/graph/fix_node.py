"""The bodies of the fix and validate nodes. (steps 7.7 to 7.11)

fix       one agent session in a new box -> a patch
validate  the host judges the patch: guards first, then tests in clean boxes
          pass -> open_pr; fail with tries and money left -> fix; else exit

Two nodes, so a crash while testing does not pay for the agent a second time.
"""

import asyncio
from decimal import Decimal
from typing import Any

from adlc.api.overview import SKILLS_DIR, load_skills, skills_text
from adlc.core.cost import ZERO, Budget
from adlc.core.enums import ArtifactKind
from adlc.core.models import Attempt, RootCause
from adlc.evidence.git import GitError
from adlc.fix.brief import build_brief, repo_rules
from adlc.fix.types import Checks, Fixer, FixJob, setup_for
from adlc.graph.state import Deps, State
from adlc.graph.trace import call_note
from adlc.guards.diff import parse_diff
from adlc.guards.diff_guard import diff_violations
from adlc.guards.gitleaks import gitleaks_violations, locate
from adlc.guards.secrets import secret_violations
from adlc.privacy.redact import redact_text
from adlc.rca.drift import target_head
from adlc.sandbox.docker import PatchError


def money_left(deps: Deps, budget: Budget) -> Decimal:
    caps = deps.config.caps
    return min(caps.fix_usd - budget.spent.get("fix", ZERO), caps.run_usd - budget.total)


async def run_attempt(deps: Deps, fixer: Fixer, state: State) -> dict[str, Any]:
    key = state["ticket"]["key"]
    rca = RootCause.model_validate(state["rca"])
    service = deps.config.services[state["triage"]["service"]]
    repo = service.repo_path.expanduser()
    budget = Budget.from_state(deps.config.caps, state.get("spent"))
    cap = money_left(deps, budget)
    if cap <= 0:
        return {"exit_reason": "budget"}
    scanner = deps.config.gitleaks
    if scanner is not None:
        locate(scanner)  # before paying for the agent: no scanner, no attempt
    previous = state.get("attempts") or []
    last = Attempt.model_validate(previous[-1]) if previous else None
    try:
        base = state.get("fix_base") or await target_head(repo, service.target_branch)
        rules = await repo_rules(repo, base, service.profile)
        skills = skills_text(
            load_skills(SKILLS_DIR, state["triage"]["service"]), rca.files_to_change
        )
        if skills:  # the team's own fix patterns come first: the repo rules may be cut short
            rules = f"Fix patterns the team wants followed:\n{skills}\n\n{rules}"
    except GitError:
        return {"exit_reason": "evidence_failed"}
    setup = setup_for(service)
    brief = build_brief(rca, last, rules, setup.toolchain if setup else "python")
    # to_thread: Docker calls block, and the runner must keep serving other tickets
    run = await asyncio.to_thread(
        fixer.attempt, FixJob(repo, base, brief.system, brief.prompt, cap, setup)
    )
    budget.spent["fix"] = budget.spent.get("fix", ZERO) + run.usd
    await deps.recorder.artifact(
        key,
        ArtifactKind.transcript,
        {"attempt": len(previous) + 1, "steps": run.steps, "note": run.note, "turns": run.turns},
    )
    # The state is saved to the database, so a patch holding a secret never goes into it.
    files = parse_diff(run.patch)
    secrets = secret_violations(files)
    if scanner is not None:
        secrets += await asyncio.to_thread(gitleaks_violations, files, scanner)
    return {
        "patch": "" if secrets else run.patch,
        "patch_secrets": secrets,
        "patch_files": [f.path for f in files],
        "patch_stopped": run.stopped,
        "patch_note": redact_text(run.note)[:500],
        "fix_base": base,
        "spent": budget.to_state(),
        "call": call_note(deps.config.models["fix"].model, run.usage, run.usd),
    }


async def judge_attempt(deps: Deps, fixer: Fixer, state: State) -> dict[str, Any]:
    key = state["ticket"]["key"]
    rca = RootCause.model_validate(state["rca"])
    service = deps.config.services[state["triage"]["service"]]
    patch = state.get("patch", "")
    attempts = state.get("attempts") or []
    number = len(attempts) + 1

    files = parse_diff(patch)
    # with a secret there is no patch to look at: only what the fix node found
    violations = state.get("patch_secrets") or diff_violations(
        files, rca.files_to_change, deps.config.diff, service.blocked_paths
    )
    violations = list(violations)
    checks = Checks(tests_passed=False, lint_passed=False)
    if not violations:  # code that broke a rule is never run, even in a box
        try:
            checks = await asyncio.to_thread(
                fixer.check,
                service.repo_path.expanduser(),
                state["fix_base"],
                patch,
                rca.files_to_change,
                setup_for(service),
            )
        except PatchError as error:  # Docker trouble is not the agent's fault: let it raise
            violations.append(str(error))

    changed = state.get("patch_files", [])
    attempt = Attempt(
        number=number,
        stopped=state.get("patch_stopped", "error"),
        tests_passed=checks.tests_passed,
        lint_passed=checks.lint_passed,
        test_output=redact_text(checks.test_output),
        lint_output=redact_text(checks.lint_output),
        files_changed=changed,
        lines_changed=sum(len(f.added) + len(f.removed) for f in files),
        violations=[redact_text(v) for v in violations + checks.violations],
        agent_note=state.get("patch_note", ""),
    )
    kept: dict[str, Any] = {"attempt": number, "files": changed}
    if patch:
        kept["diff"] = patch
    await deps.recorder.artifact(key, ArtifactKind.diff, kept)
    await deps.recorder.artifact(key, ArtifactKind.test_log, attempt.model_dump())

    update: dict[str, Any] = {
        "attempts": [*attempts, attempt.model_dump()],
        "attempt_result": {
            "number": number,
            "passed": attempt.passed,
            "stopped": attempt.stopped,
            "violations": attempt.violations,
        },
    }
    if attempt.passed:
        return update | {"next": "open_pr"}  # `patch` stays in the state for the PR
    update["patch"] = ""
    budget = Budget.from_state(deps.config.caps, state.get("spent"))
    why = "; ".join(attempt.violations) or (
        "the tests failed" if not attempt.tests_passed else "lint failed"
    )
    if attempt.stopped == "budget" or money_left(deps, budget) <= 0:
        return update | {"exit_reason": "budget"}
    if number >= deps.config.caps.fix_attempts:
        return update | {"exit_reason": "could_not_fix", "exit_detail": f"Last try: {why}"}
    return update | {"next": "fix"}
