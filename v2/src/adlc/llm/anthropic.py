"""Claude over the Messages API, behind the same LLM interface as the mock.

Plain httpx, not the `anthropic` package: a new dependency needs an OK first.

Three things here are about money and not about answers:
- `cache_control` marks the stable front of a conversation, so step 2 onwards reads it cheaply.
- token counts come from the response `usage`, never from our own estimate.
- a call that fails raises and is not charged; a retry that succeeds is charged once.

A bad *answer* (refused, cut off, not JSON) was still paid for, so it is returned with its
usage and left empty. The caller's validation turns it into a normal "invalid answer".
"""

import json
from typing import Any

import httpx

from adlc.core.retry import RetryTransport
from adlc.llm.base import LLMError
from adlc.llm.types import JsonResult, Message, StepResult, ToolCall, ToolSpec, Usage

BASE_URL = "https://api.anthropic.com"
API_VERSION = "2026-10-21"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5")  # re-run a refused call elsewhere
CACHE = {"type": "ephemeral"}
# Structured outputs reject these. Pydantic still checks them when it validates the answer.
UNSUPPORTED = {
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "uniqueItems",
    "pattern",
    "default",
}


def make_client(
    api_key: str,
    timeout: float = 600.0,
    transport: httpx.AsyncBaseTransport | None = None,  # tests pass a MockTransport here
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=BASE_URL,
        headers={"x-api-key": api_key, "anthropic-version": API_VERSION},
        timeout=httpx.Timeout(timeout, connect=10.0),
        # A model call changes nothing outside, so repeating a POST is harmless.
        transport=transport or RetryTransport(retry_posts=True),
    )


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The JSON schema as structured outputs accept it: closed objects, no size limits."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in UNSUPPORTED:
            continue
        if key in ("properties", "$defs"):  # here the keys are names, not schema words
            out[key] = {name: strict_schema(sub) for name, sub in value.items()}
        elif key == "items":
            out[key] = strict_schema(value)
        elif key in ("anyOf", "allOf"):
            out[key] = [strict_schema(sub) for sub in value]
        else:
            out[key] = value
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


def wire_messages(messages: list[Message]) -> list[dict[str, Any]]:
    """Our messages as API messages. Tool results travel inside a `user` message, and results
    that sit next to each other must share one."""
    wire: list[dict[str, Any]] = []

    def add(role: str, blocks: list[dict[str, Any]]) -> None:
        if not blocks:
            return
        if wire and wire[-1]["role"] == role:
            wire[-1]["content"] += blocks
        else:
            wire.append({"role": role, "content": blocks})

    for m in messages:
        if m.role == "tool":
            result: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": m.tool_call_id,
                "content": m.content,
            }
            if m.content.startswith("error:"):
                result["is_error"] = True
            add("user", [result])
            continue
        if m.role == "assistant" and m.provider_blocks:
            add("assistant", [dict(block) for block in m.provider_blocks])  # exactly as received
            continue
        blocks: list[dict[str, Any]] = []
        if m.content:
            blocks.append({"type": "text", "text": m.content})
        blocks += [
            {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
            for c in m.tool_calls
        ]
        if m.cache_point and blocks:
            blocks[-1]["cache_control"] = CACHE
        add(m.role, blocks)
    return wire


def usage_from(raw: dict[str, Any]) -> Usage:
    return Usage(
        input=raw.get("input_tokens") or 0,
        cache_write=raw.get("cache_creation_input_tokens") or 0,
        cache_read=raw.get("cache_read_input_tokens") or 0,
        output=raw.get("output_tokens") or 0,
    )


def text_of(blocks: list[dict[str, Any]]) -> str:
    return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")


class AnthropicLLM:
    def __init__(self, client: httpx.AsyncClient, model: str, effort: str | None = None) -> None:
        self._client = client
        self._model = model
        self._effort = effort

    @property
    def model(self) -> str:
        return self._model

    def _body(self, system: str, messages: list[Message], max_tokens: int) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self._model,
            "max_tokens": max_tokens,
            "system": [{"type": "text", "text": system, "cache_control": CACHE}],
            "messages": wire_messages(messages),
        }
        if self._effort:
            body["output_config"] = {"effort": self._effort}
        return body

    async def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        headers = {}
        if self._model in FALLBACK_MODELS:
            body["fallbacks"] = "default"
            headers["anthropic-beta"] = FALLBACK_BETA
        try:
            response = await self._client.post("/v1/messages", json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise LLMError(f"could not reach the model: {type(exc).__name__}") from exc
        if response.status_code != 200:
            try:
                error = response.json()["error"]
                detail = f"{error.get('type', '')}: {error.get('message', '')}"
            except (ValueError, KeyError, TypeError, AttributeError):
                detail = response.reason_phrase
            raise LLMError(f"model call failed ({response.status_code}) {detail[:300]}")
        data: dict[str, Any] = response.json()
        return data

    async def complete_json(
        self,
        key: str,
        system: str,
        messages: list[Message],
        schema: dict[str, Any],
        max_tokens: int,
    ) -> JsonResult:
        body = self._body(system, messages, max_tokens)
        body.setdefault("output_config", {})["format"] = {
            "type": "json_schema",
            "schema": strict_schema(schema),
        }
        reply = await self._post(body)
        data: Any = {}
        if reply.get("stop_reason") == "end_turn":
            try:
                data = json.loads(text_of(reply.get("content", [])))
            except ValueError:
                data = {}
        return JsonResult(
            data=data if isinstance(data, dict) else {},
            usage=usage_from(reply.get("usage", {})),
            model=reply.get("model", self._model),
        )

    async def step(
        self,
        key: str,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        max_tokens: int,
    ) -> StepResult:
        body = self._body(system, messages, max_tokens)
        if tools:
            body["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]
            body["cache_control"] = CACHE  # also cache the turns so far, for the next step
        reply = await self._post(body)
        blocks: list[dict[str, Any]] = reply.get("content", [])
        stop = reply.get("stop_reason")
        # A cut-off or refused turn may hold half a tool call: never run it, never replay it.
        whole = stop not in ("max_tokens", "refusal")
        calls = [
            ToolCall(id=b["id"], name=b["name"], arguments=b.get("input") or {})
            for b in blocks
            if whole and b.get("type") == "tool_use"
        ]
        return StepResult(
            text="" if stop == "refusal" else text_of(blocks),
            tool_calls=calls,
            usage=usage_from(reply.get("usage", {})),
            model=reply.get("model", self._model),
            blocks=blocks if whole else [],
        )
