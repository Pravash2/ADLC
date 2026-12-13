from decimal import Decimal

import pytest

from adlc.agent.loop import StopReason
from adlc.core.cost import BudgetExceeded
from adlc.core.models import EvidenceItem, RootCause
from adlc.graph.state import EXITS
from adlc.rca.grounding import Grounding, ground_rca
from adlc.rca.run import Settled, rca_exit, settle_rca

COUNTS = {"src/a.ts": 10, "src/b.ts": 10}


def item(file: str = "src/a.ts", line: int = 1) -> EvidenceItem:
    return EvidenceItem(claim="c", file=file, line=line)


def make(items: list[EvidenceItem] | None = None, confidence: str = "high") -> RootCause:
    return RootCause(
        summary="The lookup crashes when the id is unknown.",
        evidence=items or [item(line=1), item(line=2)],
        ruled_out=[],
        fix_plan="Use a default value.",
        files_to_change=["src/a.ts"],
        confidence=confidence,  # type: ignore[arg-type]
    )


GOOD = make().model_dump_json()


class Spy:
    """A retry and a ground that remember how they were called."""

    def __init__(self, retry_answer: str = "", retry_error: Exception | None = None) -> None:
        self.retry_answer, self.retry_error = retry_answer, retry_error
        self.prompts: list[str] = []
        self.grounded: list[RootCause] = []

    async def retry(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.retry_error:
            raise self.retry_error
        return self.retry_answer

    async def ground(self, rca: RootCause) -> Grounding:
        self.grounded.append(rca)
        return ground_rca(rca, COUNTS, [])


async def settle(stop: StopReason, text: str, spy: Spy) -> Settled:
    return await settle_rca(stop, text, spy.retry, spy.ground)


# --- rca_exit ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stop", "expected"),
    [
        (StopReason.budget, "budget"),
        (StopReason.done, "rca_failed"),
        (StopReason.max_steps, "rca_failed"),
        (StopReason.deadline, "rca_failed"),
    ],
)
def test_no_rca_exits_by_how_the_loop_stopped(stop: StopReason, expected: str) -> None:
    assert rca_exit(Settled(None, stop)) == expected


def test_a_low_confidence_rca_exits_with_low_confidence() -> None:
    assert rca_exit(Settled(make(confidence="low"), StopReason.done)) == "low_confidence"


@pytest.mark.parametrize("confidence", ["medium", "high"])
def test_a_medium_or_high_rca_goes_on_to_gate_1(confidence: str) -> None:
    assert rca_exit(Settled(make(confidence=confidence), StopReason.done)) is None


def test_a_low_rca_found_when_the_loop_stopped_early_is_still_just_low_confidence() -> None:
    assert rca_exit(Settled(make(confidence="low"), StopReason.budget)) == "low_confidence"


def test_every_exit_rca_exit_can_return_has_a_message() -> None:
    for exit_reason in ("budget", "rca_failed", "low_confidence"):
        assert exit_reason in EXITS


# --- settle_rca: the loop did not finish ------------------------------------------------------


@pytest.mark.parametrize("stop", [StopReason.budget, StopReason.max_steps, StopReason.deadline])
async def test_an_unfinished_loop_gives_nothing_and_calls_nobody(stop: StopReason) -> None:
    spy = Spy()
    result = await settle(stop, "", spy)
    assert result == Settled(None, stop)
    assert spy.prompts == [] and spy.grounded == []


async def test_text_is_ignored_when_the_loop_did_not_finish() -> None:
    spy = Spy()
    assert (await settle(StopReason.max_steps, GOOD, spy)).rca is None
    assert spy.grounded == []


# --- settle_rca: parsing ----------------------------------------------------------------------


async def test_a_valid_answer_is_grounded_and_returned_without_a_retry() -> None:
    spy = Spy()
    result = await settle(StopReason.done, GOOD, spy)
    assert result.rca is not None and result.rca.confidence == "high"
    assert result.stop == StopReason.done and result.dropped == []
    assert spy.prompts == [] and len(spy.grounded) == 1


async def test_ground_receives_the_parsed_root_cause() -> None:
    spy = Spy()
    await settle(StopReason.done, GOOD, spy)
    assert isinstance(spy.grounded[0], RootCause) and len(spy.grounded[0].evidence) == 2


async def test_an_invalid_answer_gets_one_retry_and_the_second_one_is_used() -> None:
    spy = Spy(retry_answer=GOOD)
    result = await settle(StopReason.done, "not json", spy)
    assert result.rca is not None
    assert len(spy.prompts) == 1 and "not valid JSON" in spy.prompts[0]


async def test_two_invalid_answers_give_nothing_and_ground_is_never_called() -> None:
    spy = Spy(retry_answer="still not json")
    result = await settle(StopReason.done, "not json", spy)
    assert result == Settled(None, StopReason.done)
    assert len(spy.prompts) == 1 and spy.grounded == []


# --- settle_rca: grounding --------------------------------------------------------------------


async def test_claims_that_fail_grounding_are_dropped_and_reported() -> None:
    answer = make([item(line=1), item("src/ghost.ts", 1), item(line=2)])
    result = await settle(StopReason.done, answer.model_dump_json(), Spy())
    assert result.rca is not None
    assert [e.line for e in result.rca.evidence] == [1, 2] and result.rca.confidence == "high"
    assert result.dropped == ["src/ghost.ts:1: file not found"]


async def test_too_few_good_claims_lower_the_confidence() -> None:
    answer = make([item(line=1), item("src/ghost.ts", 1)])
    result = await settle(StopReason.done, answer.model_dump_json(), Spy())
    assert result.rca is not None and result.rca.confidence == "low"
    assert len(result.rca.evidence) == 1


async def test_no_good_claim_at_all_gives_no_rca_but_still_lists_why() -> None:
    answer = make([item("src/x.ts", 1), item("src/y.ts", 1)])
    result = await settle(StopReason.done, answer.model_dump_json(), Spy())
    assert result.rca is None and result.stop == StopReason.done
    assert result.dropped == ["src/x.ts:1: file not found", "src/y.ts:1: file not found"]


async def test_the_rest_of_the_rca_is_left_as_the_model_wrote_it() -> None:
    original = make([item(line=1), item("src/ghost.ts", 1), item(line=2)])
    result = await settle(StopReason.done, original.model_dump_json(), Spy())
    assert result.rca is not None
    assert result.rca.summary == original.summary and result.rca.fix_plan == original.fix_plan


# --- settle_rca: errors are not hidden --------------------------------------------------------


async def test_a_budget_stop_during_the_retry_is_not_swallowed() -> None:
    spy = Spy(retry_error=BudgetExceeded("rca", Decimal("0.60"), Decimal("0.61")))
    with pytest.raises(BudgetExceeded):
        await settle(StopReason.done, "not json", spy)


async def test_an_error_from_ground_is_not_swallowed() -> None:
    async def boom(rca: RootCause) -> Grounding:
        raise RuntimeError("git is gone")

    async def never(prompt: str) -> str:
        raise AssertionError("no retry expected")

    with pytest.raises(RuntimeError, match="git is gone"):
        await settle_rca(StopReason.done, GOOD, never, boom)
