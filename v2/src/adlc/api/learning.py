"""What the gates teach (phase F): how often people say yes, why they say no, what to change.

Suggestions come from keywords in the reasons people typed at the gates. No model is called,
so this page is free and the same reasons always give the same suggestions.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Decided:
    key: str  # the ticket
    gate: str  # "rca" (Gate 1) or "merge" (Gate 2)
    decision: str  # approved, rejected, changes_requested
    comment: str
    by: str
    at: datetime


@dataclass(frozen=True)
class Theme:
    code: str
    label: str
    words: tuple[str, ...]
    suggestion: str


# Checked in this order; one reason may fit several themes.
THEMES = (
    Theme(
        "wrong_cause",
        "The root cause was wrong",
        ("wrong cause", "not the cause", "root cause", "misread", "symptom", "wrong reason"),
        "Add a prompt module for this bug class (prompt_modules in adlc.yaml) that asks for the "
        "log or stack line proving the cause before any fix is suggested.",
    ),
    Theme(
        "wrong_place",
        "It looked in the wrong file",
        ("wrong file", "wrong module", "wrong component", "wrong place", "other file", "elsewhere"),
        "Make the evidence point the right way: check the error source project name in the "
        "project's settings, and say in the repo's CLAUDE.md where each feature lives.",
    ),
    Theme(
        "tests",
        "Tests were missing or weak",
        ("test", "coverage", "regression", "assert"),
        "Ask for a failing test first: add 'every fix adds a test that fails before it' to the "
        "project's profile or the repo's CLAUDE.md.",
    ),
    Theme(
        "too_big",
        "The change was too big",
        ("too big", "too large", "too much", "scope", "refactor", "unrelated", "unnecessary"),
        "Lower diff.max_files and diff.max_lines in adlc.yaml, or add the touched folders to the "
        "project's blocked paths.",
    ),
    Theme(
        "style",
        "It did not follow the repo's style",
        ("style", "naming", "lint", "format", "convention", "pattern"),
        "Write the repo's style rules into its CLAUDE.md (or the project's profile) so the fix "
        "agent reads them.",
    ),
    Theme(
        "thin_evidence",
        "Not enough evidence",
        ("more info", "more logs", "no logs", "evidence", "reproduce", "repro", "not enough"),
        "Check that the error source and log access work (Settings, Test buttons), and turn on "
        "'work on reported bugs' only where tickets describe the steps.",
    ),
)


def themes_of(comment: str) -> list[Theme]:
    text = comment.lower()
    return [t for t in THEMES if any(word in text for word in t.words)]


def summarize(rows: list[Decided]) -> dict[str, Any]:
    """The Learning page: counts per gate, the first-try rate, recent reasons, and themes."""
    gates: dict[str, Counter[str]] = {}
    for row in rows:
        gates.setdefault(row.gate, Counter())[row.decision] += 1

    first: dict[str, str] = {}  # ticket -> its first Gate 1 decision
    for row in sorted(rows, key=lambda r: r.at):
        if row.gate == "rca":
            first.setdefault(row.key, row.decision)
    first_try = (
        round(sum(d == "approved" for d in first.values()) / len(first), 2) if first else None
    )

    pushed_back = [r for r in rows if r.decision != "approved" and r.comment.strip()]
    pushed_back.sort(key=lambda r: r.at, reverse=True)
    found: dict[str, list[str]] = {}
    for row in pushed_back:
        for theme in themes_of(row.comment):
            found.setdefault(theme.code, []).append(row.key)
    themes = [
        {
            "code": t.code,
            "label": t.label,
            "count": len(found[t.code]),
            "tickets": sorted(set(found[t.code])),
            "suggestion": t.suggestion,
        }
        for t in THEMES
        if t.code in found
    ]
    themes.sort(key=lambda t: -int(str(t["count"])))
    return {
        "decisions": len(rows),
        "gates": [
            {
                "gate": gate,
                "approved": c["approved"],
                "rejected": c["rejected"],
                "changes_requested": c["changes_requested"],
            }
            for gate, c in sorted(gates.items(), key=lambda kv: (kv[0] != "rca", kv[0]))
        ],
        "first_try_rate": first_try,
        "reasons": [
            {
                "ticket": r.key,
                "gate": r.gate,
                "decision": r.decision,
                "comment": r.comment,
                "by": r.by,
                "at": r.at.isoformat(),
            }
            for r in pushed_back[:20]
        ],
        "themes": themes,
        "unmatched": sum(1 for r in pushed_back if not themes_of(r.comment)),
    }
