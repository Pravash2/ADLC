"""What the agent can see, the plan it follows and the skills it knows, for one service.

Everything here is worked out from the config, the settings and the skill files, so the page
cannot drift from what the harness really does. Nothing is called: "Configured" means the
settings are there, not that a live check passed.
"""

from pathlib import Path

from adlc.core.config import AdlcConfig, Service
from adlc.core.settings import Settings
from adlc.skills.files import MAX_SKILLS_TEXT, load_skills, skills_text

__all__ = ["MAX_SKILLS_TEXT", "SKILLS_DIR", "load_skills", "skills_text"]

SKILLS_DIR = Path(__file__).resolve().parents[3] / "skills"


def plan_for(config: AdlcConfig, name: str) -> list[dict[str, str]]:
    service = config.services[name]
    caps, models = config.caps, config.models
    evidence = (
        f"The ticket's own words and the newest code on {service.target_branch}"
        if service.accept_reports
        else f"{service.error_source.kind.title()} errors, logs and the release's code"
    )
    checks = " and ".join(
        " ".join(c) for c in (service.test_command, service.lint_command) if c
    ).replace("/node_modules/.bin/", "")
    approvers = ", ".join(service.approvers or config.approvers) or "nobody listed"
    steps = [
        (
            "Pick up the ticket",
            f"{config.tracker.project} tickets in “{config.tracker.ready_status}”"
            f" with the label “{config.labels.intake}”",
            "Jira",
        ),
        ("Triage", f"Chooses which service it belongs to ({models['triage'].model})", "Model"),
        ("Gather evidence", evidence, "Code"),
        (
            "Find the root cause",
            f"{models['rca'].model}, at most {caps.rca_steps} steps and ${caps.rca_usd}",
            "Model",
        ),
        ("Gate 1: approve the analysis", f"A person decides: {approvers}", "Gate"),
        (
            "Write the fix",
            f"{models['fix'].model} in a Docker box with no network; up to "
            f"{caps.fix_attempts} attempts, ${caps.fix_usd}. Never touches "
            f"{', '.join(service.blocked_paths or config.diff.blocked)}",
            "Sandbox",
        ),
        (
            "Check it",
            f"{checks} must pass; at most {config.diff.max_files} files "
            f"and {config.diff.max_lines} lines",
            "CI",
        ),
        (
            "Open the pull request",
            f"Into {service.target_branch}",
            "GitHub" if config.pull_requests == "github" else "Local",
        ),
        ("Gate 2: merge", "A person merges. The agent never does", "Gate"),
    ]
    return [{"n": str(i), "name": n, "detail": d, "tag": t} for i, (n, d, t) in enumerate(steps, 1)]


def connections_for(
    settings: Settings,
    config: AdlcConfig,
    service: Service,
    jira_mode: str,
    tracker_ready: bool,
    github_ready: bool,
) -> list[dict[str, str]]:
    def row(name: str, used: str, access: str, ok: bool | None) -> dict[str, str]:
        status = "Not used" if ok is None else "Configured" if ok else "Not set up"
        return {"name": name, "used_for": used, "access": access, "status": status}

    rows = [
        row(
            f"Jira ({jira_mode or 'file'})",
            "Tickets, comments, labels and status",
            "Read + write",
            tracker_ready,
        )
    ]
    if service.accept_reports:
        rows.append(
            row(service.error_source.kind.title(), "Not needed: reports are used", "-", None)
        )
    elif service.error_source.kind == "sentry":
        rows.append(
            row("Sentry", "Errors and stack traces", "Read-only", bool(settings.sentry_auth_token))
        )
    else:
        rows.append(row("Elastic", "Production logs", "Read-only", bool(settings.elastic_url)))
    rows.append(
        row(
            "Git (local clone)",
            str(service.repo_path),
            "Read-only",
            service.repo_path.expanduser().is_dir(),
        )
    )
    rows.append(
        row("GitHub", "Pushes the branch and opens the PR", "Branch + PR", github_ready)
        if config.pull_requests == "github"
        else row("Local patches", "PRs are written to v2/prs/", "Files only", True)
    )
    for provider in sorted({m.provider for m in config.models.values()}):
        stages = ", ".join(s for s, m in config.models.items() if m.provider == provider)
        key = {"openai": settings.openai_api_key, "anthropic": settings.anthropic_api_key}.get(
            provider
        )
        rows.append(
            row(
                provider.title(),
                f"Model calls for {stages} (paid)",
                "Calls only",
                True if provider in ("mock", "bedrock") else bool(key),
            )
        )
    rows.append(
        row(
            "Langfuse",
            "Traces and cost",
            "Write",
            bool(settings.langfuse_host and settings.langfuse_secret_key),
        )
    )
    rows.append(row("Docker sandbox", service.sandbox_image or "default image", "No network", True))
    return rows
