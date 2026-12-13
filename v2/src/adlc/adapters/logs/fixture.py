"""Log lines from a recorded file: <scenario>/logs.json -> {"logs": [LogLine, ...]}."""

import json
from datetime import timedelta
from pathlib import Path

from adlc.core.models import ErrorEvent, LogLine
from adlc.evidence.select import parse_ts


class FixtureLogSource:
    def __init__(self, scenario_dir: Path) -> None:
        raw = json.loads((scenario_dir / "logs.json").read_text(encoding="utf-8"))
        self._logs = [LogLine.model_validate(x) for x in raw["logs"]]

    async def logs_for(self, event: ErrorEvent) -> list[LogLine]:
        return list(self._logs)  # a real source searches by the event's error or trace id

    async def search(self, query: str, around: str, hours: int) -> list[LogLine]:
        centre = parse_ts(around)
        if centre is None:
            return []
        window = timedelta(hours=hours)
        return [
            x
            for x in self._logs
            if query.lower() in x.message.lower()
            and (moment := parse_ts(x.ts)) is not None
            and abs(moment - centre) <= window
        ]
