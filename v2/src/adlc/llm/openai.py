"""OpenAI over the Responses API, behind the same LLM interface as Claude and the mock.

The Responses API, not Chat Completions: newer models refuse tools together with reasoning on
Chat Completions. `store: false`, so OpenAI keeps no copy of the conversation and we send the
history each time, reasoning items included.

Caching is automatic on OpenAI, so `cache_point` is ignored. Its `input_tokens` is the total,
cached tokens included; we split it, or the cheap tokens would be paid for twice.
"""

import json
from typing import Any

import httpx

from adlc.core.retry import RetryTransport
from adlc.llm.anthropic import strict_schema
from adlc.llm.base import LLMError
from adlc.llm.types import JsonResult, Message, StepResult, ToolCall, ToolSpec, Usage

BASE_URL = "https://api.openai.com"


def make_client(
    api_key: str,
    timeout: float = 600.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=BASE_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=httpx.Timeout(timeout, connect=10.0),
        transport=transport or RetryTransport(retry_posts=True),
    )


def all_required(schema: Any) -> Any:
    """OpenAI's strict mode also wants every property listed as required."""
    if isinstance(schema, list):
        return [all_required(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {key: all_required(value) for key, value in schema.items()}
    if out.get("type") == "object" and "properties" in out:
        out["required"] = list(out["properties"])
    return out


def wire_input(messages: list[Message]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "tool":
            items.append(
                {"type": "function_call_output", "call_id": m.tool_call_id, "output": m.content}
            )
            continue
        # With its reasoning, a turn goes back exactly as it came. Without (compaction removed
        # it, or another provider wrote it) the turn is rebuilt from our own fields.
        if any(b.get("type") == "reasoning" for b in m.provider_blocks):
            items += [dict(block) for block in m.provider_blocks]
            continue
        if m.content:
            items.append({"role": m.role, "content": m.content})
        items += [
            {
                "type": "function_call",
                "call_id": c.id,
                "name": c.name,
                "arguments": json.dumps(c.arguments),
            }
            for c in m.tool_calls
        ]
    return items


def usage_from(raw: dict[str, Any]) -> Usage:
    details = raw.get("input_tokens_details") or {}
    read = details.get("cached_tokens") or 0
    write = details.get("cache_write_tokens") or 0
    return Usage(
        input=max((raw.get("input_tokens") or 0) - read - write, 0),
        cache_read=read,
        cache_write=write,
        output=raw.get("output_tokens") or 0,
    )


def parts_of(output: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [
        part
        for item in output
        if item.get("type") == "message"
        for part in item.get("content") or []
        if part.get("type") == kind
    ]


def finished(reply: dict[str, Any]) -> bool:
    """False for a cut-off or refused answer: it was paid for, but must not be used."""
    return reply.get("status") == "completed" and not parts_of(reply.get("output", []), "refusal")


def arguments_of(raw: str) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return {}  # the tool then reports the missing arguments and the model tries again
    return value if isinstance(value, dict) else {}


class OpenAILLM:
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
            "instructions": system,
            "input": wire_input(messages),
            "max_output_tokens": max_tokens,
            "store": False,
        }
        if self._effort:
            body["reasoning"] = {"effort": self._effort}
        return body

    async def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._client.post("/v1/responses", json=body)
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
        body["text"] = {
            "format": {
                "type": "json_schema",
                "name": "answer",
                "strict": True,
                "schema": all_required(strict_schema(schema)),
            }
        }
        reply = await self._post(body)
        data: Any = {}
        if finished(reply):
            text = "".join(p.get("text", "") for p in parts_of(reply["output"], "output_text"))
            try:
                data = json.loads(text)
            except ValueError:
                data = {}
        return JsonResult(
            data=data if isinstance(data, dict) else {},
            usage=usage_from(reply.get("usage") or {}),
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
                {
                    "type": "function",
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                    "strict": False,  # our tools have optional arguments
                }
                for t in tools
            ]
        reply = await self._post(body)
        output: list[dict[str, Any]] = reply.get("output") or []
        whole = finished(reply)
        calls = [
            ToolCall(
                id=item["call_id"], name=item["name"], arguments=arguments_of(item["arguments"])
            )
            for item in output
            if whole and item.get("type") == "function_call"
        ]
        refused = bool(parts_of(output, "refusal"))
        text = "".join(p.get("text", "") for p in parts_of(output, "output_text"))
        return StepResult(
            text="" if refused else text,
            tool_calls=calls,
            usage=usage_from(reply.get("usage") or {}),
            model=reply.get("model", self._model),
            blocks=output if whole else [],
        )
