"""Tiny example: replay a label history to learn who holds a label NOW, and only count
changes made after the agent asked for review.

Run: uv run python learn/d6_2/example.py
"""

HISTORY = [
    ("added", "approved", "mallory"),  # before the RCA existed: must not count
    ("added", "rca-ready", "agent"),
    ("added", "approved", "sam"),
    ("removed", "approved", "sam"),  # changed their mind
    ("added", "rejected", "priya"),
]

asked = max(i for i, (_, label, _) in enumerate(HISTORY) if label == "rca-ready")
holders: dict[str, str] = {}  # label -> who put it there, like a JS object
for action, label, by in HISTORY[asked + 1 :]:
    if action == "added":
        holders[label] = by
    else:
        holders.pop(label, None)  # None: no error if it was not there
    print(f"{action:8} {label:9} by {by:6} -> {holders}")
