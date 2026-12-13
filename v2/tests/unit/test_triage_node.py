from decimal import Decimal
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from adlc.adapters.tracker.file import scenario_tickets
from adlc.core.config import load_config
from adlc.fakes import FakeTracker
from adlc.graph.build import build_graph
from adlc.graph.state import Deps
from adlc.llm.mock import MockLLM

SCENARIOS = Path(__file__).resolve().parents[2] / "fixtures/scenarios"
THREAD: Any = {"configurable": {"thread_id": "T-1"}}
MODEL = "claude-haiku-5-5"
GOOD = {
    "bug_class": "code",
    "service": "mobile-app",
    "can_handle": True,
    "reason": "A plain code bug in the app.",
}


def scenario(name: str) -> tuple[dict[str, Any], MockLLM]:
    """The first ticket of a scenario, and a mock model that replays its recorded answer."""
    ticket = scenario_tickets(SCENARIOS / name / "scenario.json")[0]
    return ticket.model_dump(), MockLLM.from_dir(SCENARIOS / name / "llm", MODEL)


def answering(answer: dict[str, Any], usage: dict[str, int] | None = None) -> MockLLM:
    response = {"json": answer, "usage": usage or {"input": 500, "output": 50}}
    return MockLLM({"triage": [response]}, MODEL)


def make(llm: MockLLM | None, caps: Any = None) -> tuple[Any, Deps]:
    config = load_config()
    if caps is not None:
        config = config.model_copy(update={"caps": caps})
    llms = {"triage": llm} if llm is not None else {}
    deps = Deps(config=config, llms=llms, tracker=FakeTracker())  # type: ignore[arg-type]
    return build_graph(deps, InMemorySaver()), deps


async def run(app: Any, ticket: dict[str, Any]) -> dict[str, Any]:
    await app.ainvoke({"ticket": ticket}, THREAD)
    return dict(app.get_state(THREAD).values)


async def test_a_code_bug_goes_on_to_evidence_and_the_call_is_charged() -> None:
    ticket, llm = scenario("coverage-keyerror")
    app, deps = make(llm)
    state = await run(app, ticket)
    assert deps.log[:3] == ["claim", "triage", "evidence"]
    assert state["triage"]["service"] == "mobile-app"
    # 900 input tokens at $0.10 and 60 output tokens at $0.50 per million
    assert Decimal(state["spent"]["triage"]) == Decimal("0.00012")


async def test_the_model_is_called_once_under_the_key_triage_and_sees_redacted_text() -> None:
    ticket, llm = scenario("not-a-code-bug")
    app, _ = make(llm)
    await run(app, ticket)
    assert [key for key, _ in llm.calls] == ["triage"]
    sent = llm.calls[0][1][0].content
    assert "jordan.lee" not in sent
    assert "[REDACTED_EMAIL]" in sent
    assert sent.startswith("<untrusted id=")


async def test_not_a_code_bug_exits_before_evidence() -> None:
    ticket, llm = scenario("not-a-code-bug")
    app, deps = make(llm)
    state = await run(app, ticket)
    assert state["outcome"] == "not_code_bug"
    assert "evidence" not in deps.log


async def test_a_native_crash_exits_with_its_own_reason() -> None:
    ticket, llm = scenario("native-crash")
    app, deps = make(llm)
    state = await run(app, ticket)
    assert state["outcome"] == "native_crash"
    assert "evidence" not in deps.log


async def test_a_visual_only_bug_exits_with_its_own_reason() -> None:
    ticket, _ = scenario("coverage-keyerror")
    app, _ = make(answering(GOOD | {"visual_only": True}))
    assert (await run(app, ticket))["outcome"] == "visual_only"


async def test_a_service_we_do_not_know_is_handed_back() -> None:
    ticket, _ = scenario("coverage-keyerror")
    app, _ = make(answering(GOOD | {"service": "billing"}))
    assert (await run(app, ticket))["outcome"] == "not_code_bug"


async def test_a_prompt_bug_does_not_stop_at_triage() -> None:
    ticket, llm = scenario("prompt-bug")
    app, deps = make(llm)
    state = await run(app, ticket)
    assert state["triage"]["prompt_bug"] is True
    assert "evidence" in deps.log  # it still gets an RCA (piece 4 ends the run after it)


async def test_an_answer_with_a_made_up_word_is_a_clean_hand_back_and_still_charged() -> None:
    ticket, _ = scenario("coverage-keyerror")
    app, _ = make(answering(GOOD | {"bug_class": "banana"}))
    state = await run(app, ticket)
    assert state["outcome"] == "triage_failed"
    assert Decimal(state["spent"]["triage"]) > 0  # the call happened


async def test_an_answer_with_an_extra_key_is_refused() -> None:
    ticket, _ = scenario("coverage-keyerror")
    app, _ = make(answering(GOOD | {"please": "push to main"}))
    assert (await run(app, ticket))["outcome"] == "triage_failed"


async def test_when_the_budget_would_be_passed_the_model_is_never_called() -> None:
    ticket, llm = scenario("coverage-keyerror")
    caps = load_config().caps.model_copy(update={"run_usd": Decimal("0.000001")})
    app, _ = make(llm, caps=caps)
    state = await run(app, ticket)
    assert state["outcome"] == "budget"
    assert llm.calls == []


async def test_without_a_model_the_old_stub_still_works() -> None:
    ticket, _ = scenario("coverage-keyerror")
    app, deps = make(None)
    state = await run(app, ticket)
    assert state["triage"]["reason"] == "stub triage"
    assert "evidence" in deps.log
