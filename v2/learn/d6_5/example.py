"""Tiny example: is the line the root cause pointed at still in the file, even if it moved?

Run: uv run python learn/d6_5/example.py
"""

release = ["def lookup(id):", "    return table[id]", ""]
moved = ["import logging", "", "def lookup(id):", "    return table[id]"]
fixed = ["def lookup(id):", "    return table.get(id)", ""]


def normalized(text: str) -> str:
    return " ".join(text.split())  # indentation and double spaces do not matter


wanted = normalized(release[2 - 1])  # line 2: lines are counted from 1, lists from 0
for name, head in [("main only moved it", moved), ("main changed it", fixed)]:
    found = any(normalized(line) == wanted for line in head)
    print(f"{name:20} {wanted!r} still there: {found}")
