"""A fake Jira in one JSON file: add a label, keep a history of who did what."""

import json
import os
import tempfile
from pathlib import Path

PATH = Path(tempfile.mkdtemp()) / "jira.json"
PATH.write_text(json.dumps({"BUG-1": {"labels": ["adlc-agent"], "history": []}}))


def load() -> dict:
    return json.loads(PATH.read_text())


def save(data: dict) -> None:
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, PATH)  # swap in one step: a crash never leaves half a file


def add_label(key: str, label: str, by: str) -> None:
    data = load()  # read, change, write back: the whole file, every time
    ticket = data[key]
    if label not in ticket["labels"]:  # adding twice does nothing
        ticket["labels"].append(label)
        ticket["history"].append({"label": label, "action": "added", "by": by})
    save(data)


add_label("BUG-1", "adlc-picked", "agent")
add_label("BUG-1", "adlc-picked", "agent")  # a repeat
print(load()["BUG-1"])
