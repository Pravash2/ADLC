import json
from pathlib import Path
from typing import Any

import pytest

from adlc.llm.base import LLM
from adlc.llm.mock import MockLLM, MockScriptError
from adlc.llm.types import Message, ToolSpec, Usage

USER = [Message(role="user", content="hi")]
READ = ToolSpec(name="read_file", description="read", parameters={})


def make(**scripts: list[dict[str, Any]]) -> MockLLM:
    return MockLLM(scripts, model="mock-1")


def test_mock_fits_the_protocol() -> None:
    llm: LLM = make()
    assert llm.model == "mock-1"


async def test_json_plays_in_order_with_usage() -> None:
    llm = make(triage=[{"json": {"a": 1}, "usage": {"input": 5}}, {"json": {"a": 2}}])
    first = await llm.complete_json("triage", "sys", USER, {}, 100)
    second = await llm.complete_json("triage", "sys", USER, {}, 100)
    assert (first.data, second.data) == ({"a": 1}, {"a": 2})
    assert first.usage == Usage(input=5)
    assert second.usage == Usage()


async def test_each_key_has_its_own_cursor() -> None:
    llm = make(a=[{"json": {"n": "a1"}}, {"json": {"n": "a2"}}], b=[{"json": {"n": "b1"}}])
    assert (await llm.complete_json("a", "", USER, {}, 1)).data == {"n": "a1"}
    assert (await llm.complete_json("b", "", USER, {}, 1)).data == {"n": "b1"}
    assert (await llm.complete_json("a", "", USER, {}, 1)).data == {"n": "a2"}


async def test_runs_out_and_unknown_key_raise() -> None:
    llm = make(a=[{"json": {}}])
    await llm.complete_json("a", "", USER, {}, 1)
    with pytest.raises(MockScriptError, match="ran out"):
        await llm.complete_json("a", "", USER, {}, 1)
    with pytest.raises(MockScriptError, match="no mock script"):
        await llm.complete_json("nope", "", USER, {}, 1)


async def test_step_returns_tool_calls_with_ids_then_final_text() -> None:
    llm = make(
        fix=[
            {"tool_calls": [{"name": "read_file", "arguments": {"path": "x"}}]},
            {"text": "done", "usage": {"output": 3}},
        ]
    )
    r1 = await llm.step("fix", "", USER, [READ], 100)
    assert not r1.done
    assert r1.tool_calls[0].name == "read_file"
    assert r1.tool_calls[0].id == "fix-1-0"
    r2 = await llm.step("fix", "", USER, [READ], 100)
    assert r2.done
    assert r2.text == "done"
    assert r2.usage.output == 3


async def test_step_refuses_a_tool_that_was_not_offered() -> None:
    llm = make(fix=[{"tool_calls": [{"name": "delete_everything"}]}])
    with pytest.raises(MockScriptError, match="not offered"):
        await llm.step("fix", "", USER, [READ], 100)


async def test_calls_are_recorded() -> None:
    llm = make(a=[{"json": {}}])
    await llm.complete_json("a", "", USER, {}, 1)
    assert llm.calls == [("a", USER)]


def test_from_dir_reads_files(tmp_path: Path) -> None:
    (tmp_path / "triage.json").write_text(json.dumps({"responses": [{"json": {"ok": True}}]}))
    llm = MockLLM.from_dir(tmp_path, "mock-1")
    assert llm.calls == []
