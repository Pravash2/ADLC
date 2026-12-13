"""Crash details from a recorded file: <scenario>/events.json -> {"events": [ErrorEvent, ...]}."""

import json
from pathlib import Path

from adlc.core.models import ErrorEvent


class FixtureErrorSource:
    def __init__(self, scenario_dir: Path) -> None:
        raw = json.loads((scenario_dir / "events.json").read_text(encoding="utf-8"))
        self._events = {e.error_id: e for e in map(ErrorEvent.model_validate, raw["events"])}

    async def get(self, error_id: str) -> ErrorEvent | None:
        return self._events.get(error_id)
