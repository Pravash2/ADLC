"""The OpenAI adapter against saved sample responses. No network, no key, no money."""

import json
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from adlc.agent.context import compact
from adlc.core.config import load_config
from adlc.core.models import RootCause, Triage
from adlc.core.settings import Settings
from adlc.llm.base import LLMError
from adlc.llm.factory import ModelSetupError, build_llms
from adlc.llm.openai import OpenAILLM, make_client
from adlc.llm.types import Message, ToolCall, ToolSpec

REASONING = {"type": "reasoning", "id": "rs_1", "encrypted_content": "zz", "summary": []}


def call(call_id: str, name: str, arguments: str) -> dict[str, Any]:
    return {"type": "function_call", "call_id": call_id, "name": name, "arguments": arguments}


def message(kind: str, text: str) -> dict[str, Any]:
    key = "refusal" if kind == "refusal" else "text"
    return {"type": "message", "role": "assistant", "content": [{"type": kind, key: text}]}


def reply(*output: dict[str, Any], status: str = "completed") -> dict[str, Any]:
    usage = {
        "input_tokens": 1000,
        "input_tokens_details": {"cached_tokens": 600, "cache_write_tokens": 100},
        "output_tokens": 40,
    }
    return {"model": "gpt-x", "status": status, "output": list(output), "usage": usage}


class Api:
    def __init__(self, *replies: Any) -> None:
        self.replies = list(replies)
        self.sent: list[dict[str, Any]] = []
        self.headers: list[httpx.Headers] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(json.loads(request.content))
        self.headers.append(request.headers)
        answer = self.replies.pop(0)
        if isinstance(answer, int):
            return httpx.Response(answer, json={"error": {"type": "bad", "message": "nope"}})
        return httpx.Response(200, json=answer)

    def llm(self, effort: str | None = "low") -> OpenAILLM:
        client = make_client("KEY", transport=httpx.MockTransport(self.handle))
        return OpenAILLM(client, "gpt-x", effort)


ASK = [Message(role="user", content="why?", cache_point=True)]


async def test_json_answer_and_cached_tokens_are_not_paid_twice() -> None:
    api = Api(reply(REASONING, message("output_text", '{"ok": true}')))
    result = await api.llm().complete_json("triage", "sort", ASK, Triage.model_json_schema(), 90)
    assert result.data == {"ok": True}
    usage = result.usage
    assert (usage.input, usage.cache_read, usage.cache_write, usage.output) == (300, 600, 100, 40)
    sent = api.sent[0]
    assert (sent["store"], sent["instructions"], sent["max_output_tokens"]) == (False, "sort", 90)
    assert sent["reasoning"] == {"effort": "low"}
    assert sent["input"] == [{"role": "user", "content": "why?"}]
    schema = sent["text"]["format"]["schema"]
    assert schema["required"] == list(Triage.model_fields)
    assert schema["additionalProperties"] is False
    assert api.headers[0]["authorization"] == "Bearer KEY"


async def test_nested_objects_are_strict_too() -> None:
    api = Api(reply(message("output_text", "{}")))
    await api.llm().complete_json("rca", "s", ASK, RootCause.model_json_schema(), 90)
    item = api.sent[0]["text"]["format"]["schema"]["$defs"]["EvidenceItem"]
    assert set(item["required"]) == set(item["properties"])


@pytest.mark.parametrize(
    "answer",
    [
        reply(message("output_text", '{"a"'), status="incomplete"),
        reply(message("refusal", "no")),
        reply(message("output_text", "words")),
    ],
)
async def test_a_bad_answer_is_empty_but_still_charged(answer: dict[str, Any]) -> None:
    result = await Api(answer).llm().complete_json("triage", "s", ASK, {"type": "object"}, 9)
    assert result.data == {} and result.usage.output == 40


async def test_tool_calls_and_the_next_turn() -> None:
    api = Api(reply(REASONING, call("c1", "grep", '{"q": "x"}')), reply())
    spec = ToolSpec(name="grep", description="search", parameters={"type": "object"})
    llm = api.llm()
    first = await llm.step("rca", "s", ASK, [spec], 100)
    assert first.tool_calls == [ToolCall(id="c1", name="grep", arguments={"q": "x"})]
    assert api.sent[0]["tools"][0]["type"] == "function"
    history = [
        *ASK,
        Message(role="assistant", tool_calls=first.tool_calls, provider_blocks=first.blocks),
        Message(role="tool", tool_call_id="c1", content="found"),
    ]
    await llm.step("rca", "s", history, [spec], 100)
    assert api.sent[1]["input"][1:] == [
        REASONING,
        call("c1", "grep", '{"q": "x"}'),
        {"type": "function_call_output", "call_id": "c1", "output": "found"},
    ]
    # after compaction the reasoning is gone and the call is rebuilt from our own fields
    edited = compact(
        [*history[:2], history[2].model_copy(update={"content": "y" * 900})],
        trigger=1,
        keep_recent=0,
    )
    api.replies = [reply()]
    await llm.step("rca", "s", edited, [spec], 100)
    kinds = [item.get("type") for item in api.sent[2]["input"]]
    assert kinds == [None, "function_call", "function_call_output"]


@pytest.mark.parametrize("status", ["incomplete"])
async def test_half_a_tool_call_is_never_run(status: str) -> None:
    result = await Api(reply(call("c1", "g", "{"), status=status)).llm().step("r", "s", ASK, [], 9)
    assert (result.tool_calls, result.blocks) == ([], [])


async def test_broken_arguments_do_not_crash() -> None:
    result = await Api(reply(call("c1", "g", "{nope"))).llm().step("r", "s", ASK, [], 9)
    assert result.tool_calls[0].arguments == {}


async def test_a_failed_call_raises() -> None:
    with pytest.raises(LLMError, match="400.*nope"):
        await Api(400).llm().step("rca", "s", ASK, [], 9)


def test_switching_to_openai_is_one_name() -> None:
    config = load_config().with_models("openai")
    assert {m.provider for m in config.models.values()} == {"openai"}
    settings = Settings.model_construct(
        database_url=SecretStr("x"), openai_api_key=SecretStr("K"), anthropic_api_key=None
    )
    llms = build_llms(config, settings)
    assert sorted(llms) == ["fix", "rca", "triage"]
    with pytest.raises(ModelSetupError, match="ANTHROPIC_API_KEY"):
        build_llms(load_config().with_models("anthropic"), settings)
    with pytest.raises(ValueError, match="no model set"):
        load_config().with_models("gemini")
