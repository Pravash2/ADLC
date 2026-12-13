import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.core.config import PromptModule
from adlc.core.enums import ArtifactKind
from adlc.core.models import RootCause
from adlc.fakes import FakeTracker, MemoryRecorder
from adlc.graph.build import build_graph
from adlc.graph.state import Deps
from adlc.llm.mock import MockLLM
from adlc.llm.types import Message, StepResult, ToolSpec
from tests.world import make_deps, ticket

THREAD: Any = {"configurable": {"thread_id": "T-1"}}
KEY = "SCRUM-101"
USAGE = {"input": 2000, "output": 300}


def item(file: str = "src/answer.ts", line: int = 5, quote: str = "") -> dict[str, Any]:
    return {
        "claim": "the table has no entry for q-42",
        "file": file,
        "line": line,
        "log_quote": quote,
    }


def answer(items: list[dict[str, Any]] | None = None, confidence: str = "high") -> dict[str, Any]:
    return {
        "summary": "lookup() reads table[id] without checking that the id exists.",
        "evidence": items
        or [item(quote="lookup failed for q-42"), item(line=8)],  # line 8 was reworked in c4
        "ruled_out": ["the cache"],
        "fix_plan": "Return a default when the id is missing.",
        "files_to_change": ["src/answer.ts"],
        "confidence": confidence,
    }


def final(data: Any) -> dict[str, Any]:
    return {"text": data if isinstance(data, str) else json.dumps(data), "usage": USAGE}


def read_file_step() -> dict[str, Any]:
    call = {"name": "read_file", "arguments": {"path": "src/answer.ts"}}
    return {"tool_calls": [call], "usage": USAGE}


class SpyLLM:
    """Wraps the mock and remembers every system prompt and tool list it was sent."""

    def __init__(self, inner: MockLLM) -> None:
        self.inner, self.systems, self.tool_names = inner, [], []
        self.max_tokens: list[int] = []

    @property
    def model(self) -> str:
        return self.inner.model

    async def complete_json(self, *args: Any) -> Any:
        return await self.inner.complete_json(*args)

    async def step(
        self, key: str, system: str, messages: list[Message], tools: list[ToolSpec], n: int
    ) -> StepResult:
        self.systems.append(system)
        self.tool_names.append([t.name for t in tools])
        self.max_tokens.append(n)
        return await self.inner.step(key, system, messages, tools, n)


async def run(
    tmp_path: Path,
    script: list[dict[str, Any]],
    *,
    caps: dict[str, Any] | None = None,
    modules: dict[str, PromptModule] | None = None,
) -> tuple[dict[str, Any], Deps, FakeTracker, MemoryRecorder, SpyLLM, Any]:
    recorder, tracker = MemoryRecorder(), FakeTracker()
    deps = make_deps(tmp_path, recorder, tracker)
    spy = SpyLLM(MockLLM({"rca": script}, "claude-sonnet-5-5"))
    deps.llms["rca"] = spy  # type: ignore[assignment]
    update: dict[str, Any] = {}
    if caps:
        update["caps"] = deps.config.caps.model_copy(update=caps)
    if modules:
        update["prompt_modules"] = modules
    deps.config = deps.config.model_copy(update=update)
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, THREAD)
    return dict(app.get_state(THREAD).values), deps, tracker, recorder, spy, app


def posted(tracker: FakeTracker) -> list[str]:
    return [body for _, body in tracker.comments]


async def saved(recorder: MemoryRecorder, kind: ArtifactKind) -> list[dict[str, Any]]:
    return [data for _, k, data in recorder.saved.values() if k == kind]


# --- the good run -----------------------------------------------------------------------------


async def test_a_confident_grounded_rca_stops_at_gate_1_with_a_comment(tmp_path: Path) -> None:
    state, deps, tracker, _, _, app = await run(tmp_path, [read_file_step(), final(answer())])
    assert app.get_state(THREAD).next == ("gate_rca",)
    assert deps.log[-3:] == ["root_cause", "post_rca", "gate_rca"]
    assert RootCause.model_validate(state["rca"]).confidence == "high"
    assert any(b.startswith("ADLC root cause (confidence: high)") for b in posted(tracker))
    assert (KEY, "adlc-rca-ready") in tracker.labels
    assert "exit_reason" not in state


async def test_the_rca_and_the_transcript_are_saved_as_artifacts(tmp_path: Path) -> None:
    _, _, _, recorder, _, _ = await run(tmp_path, [read_file_step(), final(answer())])
    [rca] = await saved(recorder, ArtifactKind.rca)
    assert rca["confidence"] == "high" and len(rca["evidence"]) == 2
    [transcript] = await saved(recorder, ArtifactKind.transcript)
    assert [m["role"] for m in transcript["messages"]] == ["assistant", "tool", "assistant"]
    assert "You are the root-cause step" in transcript["system"]


async def test_the_model_call_is_charged_and_logged(tmp_path: Path) -> None:
    state, _, _, recorder, _, _ = await run(tmp_path, [read_file_step(), final(answer())])
    assert Decimal(state["spent"]["rca"]) > 0  # prices are for 2 calls of 2000 in / 300 out
    detail = dict([e for e in await recorder.events(KEY) if e[0] == "root_cause"][0][1])
    assert detail["input_tokens"] == 4000 and detail["output_tokens"] == 600
    assert detail["rca_stop"] == "done"


async def test_the_agent_gets_the_read_only_tools_pinned_to_the_release(tmp_path: Path) -> None:
    _, _, _, _, spy, _ = await run(tmp_path, [read_file_step(), final(answer())])
    assert spy.tool_names[0] == [
        "search_code",
        "read_file",
        "git_log",
        "git_blame",
    ]  # no logs, no Serena
    assert spy.systems[0] == spy.systems[1]  # the system prompt never changes during a run


async def test_a_gate_1_approval_then_goes_on_to_the_fix(tmp_path: Path) -> None:
    _, deps, _, _, _, app = await run(tmp_path, [final(answer())])
    await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), THREAD)
    assert "fix" in deps.log


# --- the retry --------------------------------------------------------------------------------


async def test_an_invalid_answer_is_retried_once_with_the_error_and_both_calls_are_paid(
    tmp_path: Path,
) -> None:
    state, _, _, recorder, spy, app = await run(
        tmp_path, [final("I think it is the cache"), final(answer())]
    )
    assert app.get_state(THREAD).next == ("gate_rca",)
    assert len(spy.systems) == 2
    assert spy.tool_names[1] == spy.tool_names[0]  # same tools: the history holds tool calls
    last = spy.inner.calls[-1][1][-1]
    assert last.role == "user" and "not valid JSON" in last.content
    detail = dict([e for e in await recorder.events(KEY) if e[0] == "root_cause"][0][1])
    assert detail["input_tokens"] == 4000


async def test_the_retry_is_charged_to_the_rca_budget(tmp_path: Path) -> None:
    state, _, _, _, _, _ = await run(tmp_path, [final("nope"), final(answer())])
    # sonnet: $2 / 1M input, $10 / 1M output; two calls of 2000 in and 300 out
    assert Decimal(state["spent"]["rca"]) == Decimal("0.014")


async def test_two_invalid_answers_end_the_run_as_rca_failed(tmp_path: Path) -> None:
    state, _, tracker, _, spy, _ = await run(tmp_path, [final("nope"), final("still nope")])
    assert state["exit_reason"] == "rca_failed" and len(spy.systems) == 2
    assert any("Could not reach a root cause" in b for b in posted(tracker))
    assert not any(b.startswith("ADLC root cause") for b in posted(tracker))


# --- grounding at work ------------------------------------------------------------------------


async def test_a_made_up_file_is_dropped_and_two_good_claims_keep_the_confidence(
    tmp_path: Path,
) -> None:
    items = [item(), item(line=8), item("src/ghost.ts", 3)]
    state, _, _, recorder, _, _ = await run(tmp_path, [final(answer(items))])
    assert [e["line"] for e in state["rca"]["evidence"]] == [5, 8]
    assert state["rca"]["confidence"] == "high"
    assert state["rca_dropped"] == ["src/ghost.ts:3: file not found"]
    detail = dict([e for e in await recorder.events(KEY) if e[0] == "root_cause"][0][1])
    assert detail["rca_dropped"] == ["src/ghost.ts:3: file not found"]


async def test_an_invented_file_makes_the_rca_low_confidence_and_it_is_posted_then_exits(
    tmp_path: Path,
) -> None:
    items = [item(), item("src/ghost.ts", 3)]
    state, deps, tracker, recorder, _, _ = await run(tmp_path, [final(answer(items))])
    assert state["exit_reason"] == "low_confidence" and state["outcome"] == "low_confidence"
    assert "post_rca" not in deps.log and "gate_rca" not in deps.log
    bodies = posted(tracker)
    rca_comment = next(b for b in bodies if b.startswith("ADLC root cause (confidence: low)"))
    assert "no fix was tried" in rca_comment and "ghost" not in rca_comment
    assert any(b.startswith("ADLC stopped here") for b in bodies)
    assert len(await saved(recorder, ArtifactKind.rca)) == 1  # what it has is still saved


async def test_a_quote_that_is_not_in_the_logs_drops_the_claim(tmp_path: Path) -> None:
    items = [item(quote="the database exploded"), item(line=8)]
    state, _, _, _, _, _ = await run(tmp_path, [final(answer(items))])
    assert state["rca_dropped"] == ["src/answer.ts:5: quote not in the evidence"]
    assert state["exit_reason"] == "low_confidence"


async def test_nothing_that_checks_out_is_rca_failed_with_the_reasons(tmp_path: Path) -> None:
    items = [item("src/ghost.ts", 1), item(line=99)]
    state, _, tracker, recorder, _, _ = await run(tmp_path, [final(answer(items))])
    assert state["exit_reason"] == "rca_failed" and "rca" not in state
    stopped = next(b for b in posted(tracker) if b.startswith("ADLC stopped here"))
    assert "src/ghost.ts:1: file not found" in stopped
    assert await saved(recorder, ArtifactKind.rca) == []
    assert len(await saved(recorder, ArtifactKind.transcript)) == 1


async def test_the_model_saying_low_is_never_raised(tmp_path: Path) -> None:
    state, _, _, _, _, _ = await run(tmp_path, [final(answer(confidence="low"))])
    assert state["exit_reason"] == "low_confidence" and state["rca"]["confidence"] == "low"


async def test_the_model_may_write_at_most_4k_tokens_a_call(tmp_path: Path) -> None:
    recorder = MemoryRecorder()
    deps = make_deps(tmp_path, recorder)
    spy = SpyLLM(MockLLM({"rca": [final("nope"), final("nope")]}, "claude-sonnet-5-5"))
    deps.llms["rca"] = spy  # type: ignore[assignment]
    bigger = deps.config.models["rca"].model_copy(update={"max_tokens": 32_000})
    deps.config = deps.config.model_copy(update={"models": deps.config.models | {"rca": bigger}})
    await build_graph(deps, InMemorySaver()).ainvoke({"ticket": ticket()}, THREAD)
    assert spy.max_tokens == [4096, 4096]  # the loop call and the retry


async def test_the_node_turns_on_compaction_and_the_context_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from adlc.agent.context import MAX_CONTEXT_TOKENS, compact
    from adlc.graph import rca_node

    seen: dict[str, Any] = {}
    real = rca_node.run_loop

    async def spy_loop(**kwargs: Any) -> Any:
        seen.update(kwargs)
        return await real(**kwargs)

    monkeypatch.setattr(rca_node, "run_loop", spy_loop)
    await run(tmp_path, [final(answer())])
    assert seen["prepare"] is compact and seen["max_context_tokens"] == MAX_CONTEXT_TOKENS
    assert seen["messages"][0].cache_point  # the evidence pack is the cache point


# --- caps -------------------------------------------------------------------------------------


async def test_the_step_cap_ends_the_run_as_rca_failed(tmp_path: Path) -> None:
    state, _, _, _, spy, _ = await run(tmp_path, [read_file_step()] * 3, caps={"rca_steps": 2})
    assert state["exit_reason"] == "rca_failed" and state["rca_stop"] == "max_steps"
    assert len(spy.systems) == 2


async def test_the_cost_cap_ends_the_run_as_budget_before_any_call(tmp_path: Path) -> None:
    state, _, _, _, spy, _ = await run(
        tmp_path, [final(answer())], caps={"rca_usd": Decimal("0.0001")}
    )
    assert state["exit_reason"] == "budget" and spy.systems == []


async def test_a_retry_that_does_not_fit_the_budget_is_a_budget_exit(tmp_path: Path) -> None:
    # room for the first call (worst case about $0.045) but not for a second one
    caps = {"rca_usd": Decimal("0.05")}
    state, _, _, _, spy, _ = await run(tmp_path, [final("nope"), final(answer())], caps=caps)
    assert state["exit_reason"] == "budget" and len(spy.systems) == 1


# --- step 5.7: prompt modules -----------------------------------------------------------------


async def test_with_no_module_the_prompt_is_the_base_prompt_and_no_version_is_logged(
    tmp_path: Path,
) -> None:
    from adlc.rca.prompt import BASE_SYSTEM

    state, _, _, recorder, spy, _ = await run(tmp_path, [final(answer())])
    assert spy.systems[0] == BASE_SYSTEM and "prompt_module" not in state
    detail = dict([e for e in await recorder.events(KEY) if e[0] == "root_cause"][0][1])
    assert "prompt_module" not in detail


async def test_a_configured_module_is_in_the_prompt_and_its_version_is_on_the_run(
    tmp_path: Path,
) -> None:
    modules = {"code": PromptModule(version=2, text="Check every lookup for a missing key.")}
    state, _, _, recorder, spy, _ = await run(tmp_path, [final(answer())], modules=modules)
    assert "Check every lookup for a missing key." in spy.systems[0]
    assert state["prompt_module"] == {"bug_class": "code", "version": 2}
    detail = dict([e for e in await recorder.events(KEY) if e[0] == "root_cause"][0][1])
    assert detail["prompt_module"] == {"bug_class": "code", "version": 2}


async def test_a_module_for_another_bug_class_is_not_used(tmp_path: Path) -> None:
    modules = {"config": PromptModule(version=1, text="Look at the settings first.")}
    _, _, _, _, spy, _ = await run(tmp_path, [final(answer())], modules=modules)
    assert "settings first" not in spy.systems[0]


# --- the old stub still works -----------------------------------------------------------------


async def test_without_an_rca_model_the_stub_answer_is_used(tmp_path: Path) -> None:
    deps = make_deps(tmp_path, MemoryRecorder())
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, THREAD)
    assert app.get_state(THREAD).values["rca"]["files_to_change"] == ["app/lookup.py"]
