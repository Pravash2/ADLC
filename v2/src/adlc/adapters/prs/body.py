"""The text of the pull request: why, what proves it, and what it cost."""

from collections.abc import Mapping, Sequence
from decimal import Decimal

from adlc.core.cost import ZERO, format_usd
from adlc.core.models import Attempt, RootCause
from adlc.privacy.redact import redact_text

MAX_OUTPUT = 2000


def pr_title(key: str, rca: RootCause) -> str:
    first = redact_text(rca.summary).strip().splitlines()[0]
    return f"{key}: {first}"[:72]


def pr_body(
    key: str,
    rca: RootCause,
    attempt: Attempt,
    spent: Mapping[str, str],
    reviewers: Sequence[str] = (),
    note: str = "",
) -> str:
    total = sum((Decimal(amount) for amount in spent.values()), ZERO)
    output = redact_text(attempt.test_output)[-MAX_OUTPUT:].replace("```", "'''")
    lines = [
        f"Draft fix for {key}, written by the ADLC agent. A person reviews and merges it.",
        "",
        "## Root cause",
        redact_text(rca.summary),
        "",
        f"**Fix plan:** {redact_text(rca.fix_plan)}",
        f"**Confidence:** {rca.confidence}",
        "",
        "## Evidence",
        *[f"- `{e.file}:{e.line}` {redact_text(e.claim)}" for e in rca.evidence],
        "",
        "## What was checked",
        f"- attempt {attempt.number}: the new test fails without the fix and passes with it",
        f"- files: {', '.join(attempt.files_changed)} ({attempt.lines_changed} lines)",
        "",
        "```",
        output or "(no test output)",
        "```",
        "",
        "## Cost",
        *[f"- {stage}: {format_usd(Decimal(amount))}" for stage, amount in sorted(spent.items())],
        f"- total: {format_usd(total)}",
    ]
    if note:
        lines += ["", f"**Note:** {redact_text(note)}"]
    if reviewers:
        lines += ["", f"Reviewers: {', '.join(reviewers)}"]
    return "\n".join(lines) + "\n"
