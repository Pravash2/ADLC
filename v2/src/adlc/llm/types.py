"""Our own message and tool types. Each provider adapter converts to and from these."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Usage(BaseModel):
    """The four token counts every provider maps to."""

    model_config = ConfigDict(extra="forbid")

    input: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            input=self.input + other.input,
            cache_write=self.cache_write + other.cache_write,
            cache_read=self.cache_read + other.cache_read,
            output=self.output + other.output,
        )


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class Message(BaseModel):
    role: Literal["user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str = ""
    # A hint for providers that cache prompts: "everything up to and including this message is
    # a stable prefix". Providers that cannot cache ignore it (step 5.6).
    cache_point: bool = False
    # An assistant turn exactly as the provider sent it (Claude's thinking blocks must go back
    # unchanged). Empty for the mock; other adapters ignore it.
    provider_blocks: list[dict[str, Any]] = Field(default_factory=list)


class StepResult(BaseModel):
    """One model turn: final text, or tool calls to run."""

    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: Usage
    model: str
    blocks: list[dict[str, Any]] = Field(default_factory=list)  # -> Message.provider_blocks

    @property
    def done(self) -> bool:
        return not self.tool_calls


class JsonResult(BaseModel):
    data: dict[str, Any]
    usage: Usage
    model: str
