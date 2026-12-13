import json
from typing import Any

import pytest

from adlc.core.models import RootCause
from adlc.rca.answer import MAX_ERROR_CHARS, RcaParseError, parse_rca, retry_prompt, validated_rca

GOOD: dict[str, Any] = {
    "summary": "The lookup crashes when the id is unknown.",
    "evidence": [{"claim": "no default", "file": "src/answer.ts", "line": 5}],
    "ruled_out": ["cache"],
    "fix_plan": "Use a default value.",
    "files_to_change": ["src/answer.ts"],
    "confidence": "high",
}


def text(**changes: Any) -> str:
    return json.dumps(GOOD | changes)


# --- parse_rca: the good answers --------------------------------------------------------------


def test_plain_json_becomes_a_root_cause() -> None:
    rca = parse_rca(text())
    assert isinstance(rca, RootCause)
    assert rca.confidence == "high" and rca.evidence[0].line == 5


def test_whitespace_around_the_json_is_fine() -> None:
    assert parse_rca("\n\n  " + text() + "  \n").summary.startswith("The lookup")


@pytest.mark.parametrize("fence", ["```json", "```", "```JSON"])
def test_a_markdown_fence_around_the_json_is_removed(fence: str) -> None:
    fenced = f"{fence}\n{json.dumps(GOOD, indent=2)}\n```"
    assert parse_rca(fenced).fix_plan == "Use a default value."


def test_a_fence_that_is_indented_or_follows_blank_lines_is_removed() -> None:
    assert parse_rca(f"\n\n  ```json\n{text()}\n```\n").confidence == "high"


def test_a_fence_with_trailing_spaces_is_removed() -> None:
    assert parse_rca(f"```json\n{text()}\n```  \n").confidence == "high"


# --- parse_rca: the bad answers ---------------------------------------------------------------


@pytest.mark.parametrize("bad", ["", "   ", "I think the cause is X", "{'single': 'quotes'}", "{"])
def test_text_that_is_not_json_says_so(bad: str) -> None:
    with pytest.raises(RcaParseError, match="^not valid JSON: "):
        parse_rca(bad)


def test_prose_before_the_json_is_not_accepted() -> None:
    with pytest.raises(RcaParseError, match="not valid JSON"):
        parse_rca("Here is my answer:\n" + text())


@pytest.mark.parametrize("bad", ["[]", "[1, 2]", "42", '"text"', "null", "true"])
def test_json_that_is_not_an_object_says_so(bad: str) -> None:
    with pytest.raises(RcaParseError, match="^the answer must be one JSON object$"):
        parse_rca(bad)


def test_a_missing_field_is_named() -> None:
    answer = {k: v for k, v in GOOD.items() if k != "fix_plan"}
    with pytest.raises(RcaParseError) as caught:
        parse_rca(json.dumps(answer))
    assert str(caught.value).startswith("does not match the schema: ")
    assert "fix_plan: Field required" in str(caught.value)


def test_several_problems_are_all_listed_up_to_five() -> None:
    answer = {"confidence": "very high"}  # five fields missing and a wrong value
    with pytest.raises(RcaParseError) as caught:
        parse_rca(json.dumps(answer))
    parts = str(caught.value).removeprefix("does not match the schema: ").split("; ")
    assert len(parts) == 5


def test_a_wrong_value_names_the_field_and_a_nested_problem_names_its_path() -> None:
    with pytest.raises(RcaParseError, match="confidence"):
        parse_rca(text(confidence="very high"))
    with pytest.raises(RcaParseError, match=r"evidence\.0\.line"):
        parse_rca(text(evidence=[{"claim": "c", "file": "a.ts", "line": 0}]))


def test_an_extra_field_is_refused() -> None:
    with pytest.raises(RcaParseError, match="extra_field"):
        parse_rca(text(extra_field="x"))


def test_an_empty_evidence_list_is_refused() -> None:
    with pytest.raises(RcaParseError, match="evidence"):
        parse_rca(text(evidence=[]))


def test_a_very_long_error_is_cut() -> None:
    long_item = {"claim": "c", "file": "a.ts", "line": 1, "x" * 700: 1}
    with pytest.raises(RcaParseError) as caught:
        parse_rca(text(evidence=[long_item]))
    assert len(str(caught.value)) == MAX_ERROR_CHARS


def test_the_parse_error_is_a_value_error() -> None:
    assert issubclass(RcaParseError, ValueError)


# --- validated_rca ----------------------------------------------------------------------------


class Retry:
    def __init__(self, *answers: str, error: Exception | None = None) -> None:
        self.answers, self.error = list(answers), error
        self.prompts: list[str] = []

    async def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.answers.pop(0)


async def test_a_valid_answer_is_returned_without_asking_again() -> None:
    retry = Retry()
    rca = await validated_rca(text(), retry)
    assert rca is not None and rca.confidence == "high"
    assert retry.prompts == []


async def test_a_bad_answer_gets_one_retry_with_the_error_in_the_message() -> None:
    retry = Retry(text(confidence="medium"))
    rca = await validated_rca("not json at all", retry)
    assert rca is not None and rca.confidence == "medium"
    assert len(retry.prompts) == 1
    assert retry.prompts[0] == retry_prompt("not valid JSON: Expecting value")


async def test_two_bad_answers_give_none_and_only_one_retry_was_made() -> None:
    retry = Retry("still not json", "never asked")
    assert await validated_rca("bad", retry) is None
    assert len(retry.prompts) == 1


async def test_the_second_answer_may_be_fenced_json() -> None:
    retry = Retry(f"```json\n{text()}\n```")
    assert await validated_rca("bad", retry) is not None


async def test_an_error_from_the_retry_itself_is_not_swallowed() -> None:
    retry = Retry(error=RuntimeError("budget"))
    with pytest.raises(RuntimeError, match="budget"):
        await validated_rca("bad", retry)


def test_the_retry_message_has_the_error_and_asks_for_only_json() -> None:
    message = retry_prompt("fix_plan: Field required")
    assert "fix_plan: Field required" in message and "ONLY the corrected JSON" in message
