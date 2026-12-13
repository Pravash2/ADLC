"""The Jira comment for a root cause."""

from adlc.core.models import RootCause

GATE_CLOSING = "Approve or reject this RCA to continue."


def format_rca(rca: RootCause, closing: str = GATE_CLOSING) -> str:
    evidence = "\n".join(f"- {e.file}:{e.line} {e.claim}" for e in rca.evidence)
    return (
        f"ADLC root cause (confidence: {rca.confidence})\n\n{rca.summary}\n\n"
        f"Evidence:\n{evidence}\n\nFix plan: {rca.fix_plan}\n{closing}"
    )


def mention_line(approvers: list[str]) -> str:
    """A last line that notifies the approvers, in Jira's [~username] form. Empty if nobody."""
    if not approvers:
        return ""
    return "\nReviewers: " + " ".join(f"[~{name.strip()}]" for name in approvers)
