"""Pick the useful part of the raw error data. Pure functions, no I/O."""

import re
from datetime import UTC, datetime, timedelta

from adlc.core.models import LogLine, StackFrame

# A frame whose file path has one of these is library or system code, not ours.
LIBRARY_MARKERS = (
    "node_modules/",
    "site-packages/",
    "[native code]",
    "<anonymous>",
    "node:",
)

# Lower number = more important. Anything not listed is 2.
SEVERITY = {"fatal": 0, "error": 0, "warn": 1, "warning": 1}


def parse_ts(text: str) -> datetime | None:
    """An ISO time as an aware datetime. No timezone means UTC. Garbage gives None."""
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def shape(message: str) -> str:
    """The message with every number replaced, so 'user 17' and 'user 902' look the same."""
    return re.sub(r"\d+", "#", message)


def in_app_frames(frames: list[StackFrame]) -> list[StackFrame]:
    """Keep only our own code. Library and system frames are not ours to fix."""
    return [f for f in frames if not any(marker in f.file for marker in LIBRARY_MARKERS)]


def select_logs(
    logs: list[LogLine], first_seen: str, minutes: int = 15, limit: int = 50
) -> list[LogLine]:
    """The log lines worth showing: near the first sighting, deduped, most important first."""
    centre = parse_ts(first_seen)
    if centre is None:
        return []
    window = timedelta(minutes=minutes)

    groups: dict[tuple[str, str], list[tuple[datetime, LogLine]]] = {}
    for line in logs:
        moment = parse_ts(line.ts)
        if moment is None or abs(moment - centre) > window:
            continue
        groups.setdefault((line.level, shape(line.message)), []).append((moment, line))

    merged: list[tuple[datetime, LogLine]] = []
    for members in groups.values():
        moment, first = min(members, key=lambda pair: pair[0])
        merged.append((moment, first.model_copy(update={"count": len(members)})))

    merged.sort(key=lambda p: (SEVERITY.get(p[1].level.lower(), 2), -p[1].count, p[0]))
    return [line for _, line in sorted(merged[:limit], key=lambda p: p[0])]
