"""A fake Jira kept in one JSON file. It is the only tracker in local mode.

File shape:  {"BUG-1": {...ticket fields..., "comments": [...], "history": [...]}}
Every call reads the whole file, changes it and writes it back (fine for a demo).
"""

import json
import os
from pathlib import Path
from typing import Any

from adlc.core.models import LabelChange, Ticket, TicketComment


def scenario_tickets(scenario_file: Path) -> list[Ticket]:
    """The tickets listed in a fixture's scenario.json."""
    raw = json.loads(scenario_file.read_text(encoding="utf-8"))
    return [Ticket.model_validate(t) for t in raw["tickets"]]


class FileTracker:
    def __init__(
        self, path: Path, intake_status: str, intake_label: str, actor: str = "agent"
    ) -> None:
        self._path = path
        self._status = intake_status
        self._label = intake_label
        self._actor = actor  # who the history says made a change; tests pass a human's name
        path.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self._path.exists():
            return {}
        data: dict[str, dict[str, Any]] = json.loads(self._path.read_text(encoding="utf-8"))
        return data

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)  # one step: a crash never leaves a half-written file

    def seed(self, tickets: list[Ticket]) -> None:
        """Add tickets that are not in the file yet. Existing ones are left alone."""
        data = self._load()
        for t in tickets:
            data.setdefault(t.key, {**t.model_dump(), "comments": [], "history": []})
        self._save(data)

    @staticmethod
    def _ticket(raw: dict[str, Any]) -> Ticket:
        return Ticket.model_validate(
            {k: v for k, v in raw.items() if k not in ("comments", "comment_authors", "history")}
        )

    async def search_ready(self) -> list[Ticket]:
        # TODO(pravash): return the tickets that are ready for the agent: status equal to
        #   self._status AND self._label among the ticket's labels.
        #   — hint: loop over self._load().values(); build each with self._ticket(raw);
        #   raw["status"] and raw["labels"] hold the fields you test
        ready = []
        for raw in self._load().values():
            if raw["status"] == self._status and self._label in raw["labels"]:
                ready.append(self._ticket(raw))
        return ready

    async def get(self, key: str) -> Ticket:
        return self._ticket(self._load()[key])  # unknown key: KeyError

    def comments(self, key: str) -> list[str]:
        return list(self._load()[key]["comments"])

    async def comment(self, key: str, body: str) -> None:
        data = self._load()
        data[key]["comments"].append(body)
        data[key].setdefault("comment_authors", []).append(self._actor)
        self._save(data)

    async def comment_history(self, key: str) -> list[TicketComment]:
        raw = self._load()[key]
        pairs = zip(raw["comments"], raw.get("comment_authors", []), strict=False)
        return [TicketComment(by=by, body=body) for body, by in pairs]

    async def add_label(self, key: str, label: str) -> None:
        # TODO(pravash): add the label if the ticket does not have it yet, and then add a
        #   history entry {"label": label, "action": "added", "by": self._actor}.
        #   Already there: change nothing (no second entry). Save when done.
        #   — hint: data = self._load(); data[key]["labels"]; data[key]["history"]; self._save(data)
        data = self._load()
        if label not in data[key]["labels"]:
            data[key]["labels"].append(label)
            data[key]["history"].append(
                {
                    "label": label,
                    "action": "added",
                    "by": self._actor,
                }
            )
            self._save(data)

    async def remove_label(self, key: str, label: str) -> None:
        # TODO(pravash): the mirror of add_label: if the label is there, remove it and add a
        #   history entry with action "removed". Not there: change nothing. Save when done.
        data = self._load()
        if label in data[key]["labels"]:
            data[key]["labels"].remove(label)
            data[key]["history"].append({"label": label, "action": "removed", "by": self._actor})
            self._save(data)

    async def transition(self, key: str, status: str) -> None:
        data = self._load()
        data[key]["status"] = status
        self._save(data)

    async def label_history(self, key: str) -> list[LabelChange]:
        return [LabelChange.model_validate(h) for h in self._load()[key]["history"]]
