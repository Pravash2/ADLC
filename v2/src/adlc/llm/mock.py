"""Replays recorded model answers from JSON. No network, no key, same interface.

Script file: <scenario>/llm/<key>.json -> {"responses": [ ... ]}, used in order.
A response is {"json": {...}} or {"text": "..."} or {"tool_calls": [{"name", "arguments"}]},
each with an optional "usage".
"""

import json
from pathlib import Path
from typing import Any, Self

from adlc.llm.types import JsonResult, Message, StepResult, ToolCall, ToolSpec, Usage


class MockScriptError(RuntimeError):
    """The script does not match what the harness asked for."""


class MockLLM:
    def __init__(self, scripts: dict[str, list[dict[str, Any]]], model: str) -> None:
        self._scripts = scripts
        self._model = model
        self._cursor: dict[str, int] = {}
        self.calls: list[tuple[str, list[Message]]] = []  # tests read this

    @classmethod
    def from_dir(cls, directory: Path, model: str) -> Self:
        scripts = {
            f.stem: json.loads(f.read_text())["responses"] for f in sorted(directory.glob("*.json"))
        }
        return cls(scripts, model)

    @property
    def model(self) -> str:
        return self._model

    def _next(self, key: str, messages: list[Message]) -> dict[str, Any]:
        if key not in self._scripts:
            raise MockScriptError(f"no mock script for {key!r} (add llm/{key}.json)")
        script = self._scripts[key]
        n = self._cursor.get(key, 0)
        if n >= len(script):
            raise MockScriptError(f"mock script {key!r} ran out after {len(script)} responses")
        self._cursor[key] = n + 1
        self.calls.append((key, list(messages)))
        return script[n]

    async def complete_json(
        self,
        key: str,
        system: str,
        messages: list[Message],
        schema: dict[str, Any],
        max_tokens: int,
    ) -> JsonResult:
        r = self._next(key, messages)
        if "json" not in r:
            raise MockScriptError(f"{key!r}: complete_json needs a 'json' response")
        return JsonResult(data=r["json"], usage=Usage(**r.get("usage", {})), model=self._model)

    async def step(
        self,
        key: str,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        max_tokens: int,
    ) -> StepResult:
        n = self._cursor.get(key, 0) + 1  # which response this is, counted from 1
        r = self._next(key, messages)
        offered = {t.name for t in tools}
        calls: list[ToolCall] = []
        for i, c in enumerate(r.get("tool_calls", [])):
            if c["name"] not in offered:
                raise MockScriptError(f"{key!r} step {n}: tool {c['name']!r} was not offered")
            calls.append(
                ToolCall(id=f"{key}-{n}-{i}", name=c["name"], arguments=c.get("arguments", {}))
            )
        return StepResult(
            text=str(r.get("text", "")),
            tool_calls=calls,
            usage=Usage(**r.get("usage", {})),
            model=self._model,
        )
