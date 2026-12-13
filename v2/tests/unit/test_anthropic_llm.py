"""The Claude adapter against saved sample responses. No network, no key, no money."""

import json
from decimal import Decimal
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from adlc.agent.context import compact
from adlc.agent.loop import run_loop
from adlc.core.config import load_config
from adlc.core.cost import Budget, Deadline
from adlc.core.models import RootCause, Triage
from adlc.core.retry import RetryTransport
from adlc.core.settings import Settings
from adlc.llm.anthropic import AnthropicLLM, make_client, strict_schema, wire_messages
from adlc.llm.base import LLMError
from adlc.llm.factory import ModelSetupError, build_llms
from adlc.llm.types import Message, ToolCall, ToolSpec

THINKING = {"type": "thinking", "thinking": "", "signature": "sig"}


def reply(*blocks: dict[str, Any], stop: str = "end_turn", **usage: int) -> dict[str, Any]:
    return {
        "model": "claude-sonnet-5-5",
        "stop_reason": stop,
        "content": list(blocks),
        "usage": usage or {"input_tokens": 100, "output_tokens": 20},
    }


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def use(call_id: str, name: str, **arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": call_id, "name": name, "input": arguments}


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
            error = {"type": "rate_limit_error", "message": "slow down"}
            return httpx.Response(answer, json={"error": error})
        return httpx.Response(200, json=answer)

    def llm(self, model: str = "claude-sonnet-5-5", effort: str | None = None) -> AnthropicLLM:
        client = make_client("KEY", transport=httpx.MockTransport(self.handle))
        return AnthropicLLM(client, model, effort)


ASK = [Message(role="user", content="why?")]


async def test_json_answer_and_token_counts() -> None:
    api = Api(
        reply(
            THINKING,
            text('{"ok": true}'),
            input_tokens=3,
            cache_creation_input_tokens=40,
            cache_read_input_tokens=500,
            output_tokens=7,
        )
    )
    result = await api.llm("claude-haiku-5-5", "low").complete_json(
        "triage", "sort it", ASK, Triage.model_json_schema(), 900
    )
    assert result.data == {"ok": True}
    usage = result.usage
    assert (usage.input, usage.cache_write, usage.cache_read, usage.output) == (3, 40, 500, 7)
    sent = api.sent[0]
    assert sent["output_config"]["effort"] == "low"
    assert sent["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "fallbacks" not in sent and "tools" not in sent
    assert api.headers[0]["x-api-key"] == "KEY"
    assert api.headers[0]["anthropic-version"] == "2026-10-21"


@pytest.mark.parametrize(
    "answer",
    [
        reply(text("not json")),
        reply(text('{"a": 1'), stop="max_tokens"),
        reply(stop="refusal"),
        reply(text("[1]")),
    ],
)
async def test_a_bad_answer_is_empty_but_still_charged(answer: dict[str, Any]) -> None:
    result = await Api(answer).llm().complete_json("triage", "s", ASK, {"type": "object"}, 50)
    assert result.data == {}
    assert result.usage.input == 100


def test_the_schema_loses_what_structured_outputs_reject() -> None:
    for model in (Triage, RootCause):
        schema = strict_schema(model.model_json_schema())
        flat = json.dumps(schema)
        for word in ('"minLength"', '"minimum"', '"minItems"', '"default"', '"pattern"'):
            assert word not in flat, (model.__name__, word)
        assert schema["additionalProperties"] is False
        assert set(schema["properties"]) == set(model.model_fields)


def test_a_property_named_like_a_keyword_survives() -> None:
    schema = {"type": "object", "properties": {"pattern": {"type": "string", "maxLength": 3}}}
    assert strict_schema(schema)["properties"] == {"pattern": {"type": "string"}}


async def test_tool_calls_and_fallbacks() -> None:
    api = Api(reply(THINKING, use("t1", "grep", q="x"), stop="tool_use"))
    spec = ToolSpec(name="grep", description="search", parameters={"type": "object"})
    result = await api.llm().step("rca", "s", ASK, [spec], 100)
    assert result.tool_calls == [ToolCall(id="t1", name="grep", arguments={"q": "x"})]
    assert not result.done
    assert result.blocks[0] == THINKING
    sent = api.sent[0]
    assert sent["tools"][0]["input_schema"] == {"type": "object"}
    assert sent["cache_control"] == {"type": "ephemeral"}
    assert sent["fallbacks"] == "default"
    assert api.headers[0]["anthropic-beta"] == "server-side-fallback-2026-07-01"


@pytest.mark.parametrize("stop", ["max_tokens", "refusal"])
async def test_half_a_tool_call_is_never_run(stop: str) -> None:
    result = await Api(reply(use("t1", "grep"), stop=stop)).llm().step("rca", "s", ASK, [], 10)
    assert (result.tool_calls, result.blocks) == ([], [])


def test_messages_on_the_wire() -> None:
    calls = [ToolCall(id="a", name="x"), ToolCall(id="b", name="y")]
    wire = wire_messages(
        [
            Message(role="user", content="pack", cache_point=True),
            Message(role="user", content="question"),
            Message(role="assistant", content="", tool_calls=calls),
            Message(role="tool", tool_call_id="a", content="fine"),
            Message(role="tool", tool_call_id="b", content="error: nope"),
            Message(role="assistant"),  # nothing to say: left out
            Message(role="user", content="again"),
        ]
    )
    assert [m["role"] for m in wire] == ["user", "assistant", "user"]
    assert wire[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in wire[0]["content"][1]
    assert [b["type"] for b in wire[1]["content"]] == ["tool_use", "tool_use"]
    last = wire[2]["content"]
    assert [b["type"] for b in last] == ["tool_result", "tool_result", "text"]
    assert "is_error" not in last[0] and last[1]["is_error"] is True


class Echo:
    spec = ToolSpec(name="read_file", description="read", parameters={"type": "object"})

    async def run(self, arguments: dict[str, Any]) -> str:
        return "x" * 400


async def test_thinking_goes_back_unchanged_through_the_loop() -> None:
    api = Api(
        reply(THINKING, use("t1", "read_file"), stop="tool_use"), reply(THINKING, text("done"))
    )
    prices = load_config().models["rca"].prices
    result = await run_loop(
        llm=api.llm(),
        key="rca",
        stage="rca",
        system="s",
        messages=ASK,
        tools=[Echo()],
        prices=prices,
        budget=Budget(load_config().caps),
        deadline=Deadline("rca", 5),
        max_steps=3,
        max_tokens=100,
    )
    assert result.text == "done"
    assert api.sent[1]["messages"][1]["content"] == [THINKING, use("t1", "read_file")]
    assert result.cost > Decimal("0")


def test_compaction_drops_thinking_only_when_it_edits_history() -> None:
    history = [
        Message(role="user", content="pack", cache_point=True),
        Message(
            role="assistant",
            tool_calls=[ToolCall(id="t1", name="read_file")],
            provider_blocks=[THINKING, use("t1", "read_file")],
        ),
        Message(role="tool", tool_call_id="t1", content="y" * 4000),
    ]
    assert compact(history, trigger=10_000)[1].provider_blocks == history[1].provider_blocks
    assert compact(history, trigger=10)[1].provider_blocks == [use("t1", "read_file")]


async def test_a_failed_call_raises_without_leaking_the_request() -> None:
    api = Api(400)
    with pytest.raises(LLMError, match="400.*slow down") as caught:
        await api.llm().step("rca", "secret-system", ASK, [], 10)
    assert "secret-system" not in str(caught.value)


async def test_a_retried_call_is_charged_once() -> None:
    api = Api(429, 529, reply(text("ok")))

    async def no_wait(seconds: float) -> None:
        return None

    transport = RetryTransport(httpx.MockTransport(api.handle), retry_posts=True, sleep=no_wait)
    llm = AnthropicLLM(make_client("KEY", transport=transport), "claude-sonnet-5-5")
    result = await llm.step("rca", "s", ASK, [], 10)
    assert (result.text, len(api.sent), result.usage.input) == ("ok", 3, 100)


def settings(key: str | None) -> Settings:
    return Settings.model_construct(
        database_url=SecretStr("x"), anthropic_api_key=SecretStr(key) if key else None
    )


def test_factory() -> None:
    config = load_config()
    assert build_llms(config, settings(None)) == {}  # all mock: no key needed
    for model in config.models.values():
        model.provider = "anthropic"
    with pytest.raises(ModelSetupError, match="ANTHROPIC_API_KEY"):
        build_llms(config, settings(None))
    llms = build_llms(config, settings("KEY"))
    assert {k: v.model for k, v in llms.items()} == {
        "triage": "claude-haiku-5-5",
        "rca": "claude-sonnet-5-5",
        "fix": "claude-sonnet-5-5",
    }
    config.models["rca"].provider = "bedrock"
    with pytest.raises(ModelSetupError, match="bedrock"):
        build_llms(config, settings("KEY"))
