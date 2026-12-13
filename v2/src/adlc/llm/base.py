"""The one interface every backend implements: the mock, Claude or OpenAI."""

from typing import Any, Protocol

from adlc.llm.types import JsonResult, Message, StepResult, ToolSpec


class LLMError(RuntimeError):
    """The API refused the request or could not be reached. Nothing was charged."""


class LLM(Protocol):
    """`key` names the call ("triage", "rca", "fix-attempt-2"). Real backends ignore it;
    the mock uses it to pick the recorded script."""

    @property
    def model(self) -> str: ...

    async def complete_json(
        self,
        key: str,
        system: str,
        messages: list[Message],
        schema: dict[str, Any],
        max_tokens: int,
    ) -> JsonResult: ...

    async def step(
        self,
        key: str,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        max_tokens: int,
    ) -> StepResult: ...
