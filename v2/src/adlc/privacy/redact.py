"""Find personal data and secrets in text. (Piece 1: the finder. Piece 2 will replace them.)"""

import re
from dataclasses import dataclass
from typing import Any

# (kind, pattern). If a pattern has a capture group, ONLY group 1 is the sensitive part, so
# "account number: 12345678" hides the number and keeps the words for the model to read.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # ---- secrets ----
    ("SECRET", re.compile(r"\b(?:sk-ant|sk-proj|sk-lf|pk-lf)-[A-Za-z0-9_\-]{20,}")),
    ("SECRET", re.compile(r"\bghp_[A-Za-z0-9]{20,}")),
    ("SECRET", re.compile(r"\bATATT3x[A-Za-z0-9_\-]{20,}")),
    ("SECRET", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("SECRET", re.compile(r"\beyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]{5,}")),  # a JWT
    ("SECRET", re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._\-]{20,})")),
    (
        "SECRET",
        re.compile(r"-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]+?-----END [A-Z ]+PRIVATE KEY-----"),
    ),
    (
        "SECRET",
        re.compile(r"(?<=://)([^/\s:@]+:[^/\s@]+)(?=@)"),
    ),  # user:password in a URL
    # ---- people ----
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    (
        "PHONE",
        re.compile(r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}\b"),
    ),
    ("PHONE", re.compile(r"(?<!\d)\+91[\s-]?[6-9]\d{4}[\s-]?\d{5}\b")),
    (
        "DOB",
        re.compile(
            r"(?i)\b(?:dob|date of birth|born)\b\s*[:\-]?\s*"
            r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})"
        ),
    ),
    (
        "ADDRESS",
        re.compile(
            r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s){1,3}"
            r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way)\b"
        ),
    ),
    (
        "EMPLOYEE_ID",
        re.compile(r"(?i)\b(?:employee|emp|user)[\s_-]?id\s*[:=#]?\s*([A-Za-z0-9-]{3,})"),
    ),
    # ---- money ----
    (
        "BANK_ACCOUNT",
        re.compile(r"(?i)\b(?:account|acct)(?:\s*(?:no|number|num|#))?\s*[:#]?\s*(\d{8,17})\b"),
    ),
    (
        "ROUTING",
        re.compile(r"(?i)\brouting(?:\s*(?:no|number|num|#))?\s*[:#]?\s*(\d{9})\b"),
    ),
    (
        "CREDIT_CARD",
        # not next to a letter or digit either side: a run of 16 digits inside a git sha or
        # an id ("1234567890123456abcdef...") is not a card number
        re.compile(r"(?<![0-9A-Za-z])(?:\d{4}[-\s]?){3}\d{4}(?![0-9A-Za-z])"),
    ),
]


@dataclass(frozen=True)
class Span:
    """One sensitive stretch of the text: text[start:end] is the part to hide."""

    kind: str
    start: int
    end: int


def find_spans(text: str) -> list[Span]:
    """Every match of every pattern, sorted by where it starts. Overlaps are kept (piece 2)."""
    spans = []
    for kind, pattern in PATTERNS:
        group = 1 if pattern.groups else 0
        for m in pattern.finditer(text):
            spans.append(Span(kind, m.start(group), m.end(group)))
    return sorted(spans, key=lambda s: (s.start, -s.end))


def merge_spans(spans: list[Span]) -> list[Span]:
    """Join spans that overlap into one, so no half of a secret is left behind.

    The merged span keeps the kind of the first one and covers all of them. Spans that only
    touch (one ends exactly where the next starts) stay separate.
    """
    merged: list[Span] = []
    for span in sorted(spans, key=lambda s: (s.start, -s.end)):
        if merged and span.start < merged[-1].end:
            last = merged[-1]
            merged[-1] = Span(last.kind, last.start, max(last.end, span.end))
        else:
            merged.append(span)
    return merged


def redact_text(text: str) -> str:
    """Replace every sensitive stretch with [REDACTED_<KIND>]."""
    result = text
    for span in reversed(merge_spans(find_spans(text))):
        result = result[: span.start] + f"[REDACTED_{span.kind}]" + result[span.end :]
    return result


def redact_data(data: Any) -> Any:
    """Redact every string inside a nested tool result, keeping its shape.

    Dict keys are redacted too (a key can be an email). Numbers, booleans and None pass
    through. Anything else (bytes, a set, some object) raises TypeError: if we cannot look
    inside it, we must not hand it on as if it were clean.
    """
    match data:
        case str():
            return redact_text(data)
        case None | bool() | int() | float():
            return data
        case list():
            return [redact_data(item) for item in data]
        case tuple():
            return tuple(redact_data(item) for item in data)
        case dict():
            return {redact_data(key): redact_data(value) for key, value in data.items()}
        case _:
            raise TypeError(f"cannot redact a {type(data).__name__}; refusing to pass it on")
