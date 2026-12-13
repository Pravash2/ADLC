"""The branch a fix goes on. Used by the local PR now and by GitHub in step 8.2."""

import re

PREFIX = "adlc/"  # the harness may only ever push branches that start with this
MAX_BRANCH = 40
# A key becomes part of a branch and a file name, so its shape is checked strictly.
TICKET_KEY = re.compile(r"[A-Z][A-Z0-9]*-[0-9]+")


def branch_name(key: str, summary: str) -> str:
    """`adlc/<KEY>-<words>`, whole words only, at most MAX_BRANCH characters."""
    if not TICKET_KEY.fullmatch(key):
        raise ValueError(f"not a ticket key: {key!r}")
    name = f"{PREFIX}{key}"
    for word in re.findall(r"[a-z0-9]+", summary.lower()):
        longer = f"{name}-{word}"
        if len(longer) > MAX_BRANCH:
            break
        name = longer
    return name
