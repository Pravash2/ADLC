"""Turn Serena's JSON answers into short text for the model. Pure functions: text in, text out.

Serena counts lines from 0 (its first line is line 0). Everyone else, including the model and
our other tools, counts from 1. Every line number below is shown +1.
"""

import json
import re
from typing import Any

MAX_RESULTS = 20  # find_symbol and find_references show at most this many results
MARKED = re.compile(r"\s*>\s*(\d+):(.*)")  # the line that holds the reference: '  >   7:code'


def parse(raw: str) -> Any | None:
    """The JSON in `raw`, or None if it is not JSON (Serena sends plain error text)."""
    try:
        return json.loads(raw)
    except ValueError:
        return None


def error_text(raw: str) -> str:
    return f"error: {raw[:200]}"


def format_symbols(raw: str, limit: int = MAX_RESULTS) -> str:
    """`find_symbol` JSON -> one line per symbol, like 'a/b.py:11-13 Function check_coverage'.
    At most `limit` lines, then '... N more results cut; narrow the search'."""
    items = parse(raw)
    if not isinstance(items, list):
        return error_text(raw)
    lines: list[str] = []
    for item in items:
        try:
            where = item["body_location"]
            first, last = where["start_line"] + 1, where["end_line"] + 1
            kind, name = item.get("kind", "?"), item["name_path"]
            lines.append(f"{item['relative_path']}:{first}-{last} {kind} {name}")
        except (KeyError, TypeError):
            continue  # an item we cannot read is skipped, not a crash
    if not lines:
        return "no symbols found"
    if len(lines) > limit:
        cut = len(lines) - limit
        lines = [*lines[:limit], f"... {cut} more results cut; narrow the search"]
    return "\n".join(lines)


def format_references(raw: str, limit: int = MAX_RESULTS) -> str:
    """`find_referencing_symbols` JSON -> one line per use, sorted by path then line, like
    'a/answer.py:8 (in answer): if not check(x):'. At most `limit`, then
    '... N more references cut'."""
    found = parse(raw)
    if not isinstance(found, dict):
        return error_text(raw)
    rows: list[tuple[str, int, str, str]] = []  # path, line from 1, enclosing symbol, code
    for path, kinds in found.items():
        for references in kinds.values():
            for ref in references:
                for text in str(ref.get("content_around_reference", "")).split("\n"):
                    if marked := MARKED.match(text):
                        line = int(marked.group(1)) + 1
                        rows.append(
                            (path, line, str(ref.get("name_path", "?")), marked.group(2).strip())
                        )
    if not rows:
        return "no references found"
    rows.sort(key=lambda row: (row[0], row[1]))  # sort by number, not by text: 10 after 9
    lines = [f"{path}:{line} (in {name}): {code}" for path, line, name, code in rows[:limit]]
    if len(rows) > limit:
        lines.append(f"... {len(rows) - limit} more references cut")
    return "\n".join(lines)
