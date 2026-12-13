import pytest

from adlc.core.models import ErrorEvent, StackFrame
from adlc.evidence.signature import error_signature


def event(title: str = "KeyError: 'q-42' in lookup", **kw: object) -> ErrorEvent:
    frames = [
        StackFrame(file="node_modules/x/y.js", line=9, function="lib"),
        StackFrame(file="src/other.ts", line=1, function="handler"),
        StackFrame(file="src/answer.ts", line=5, function="lookup"),
    ]
    return ErrorEvent(
        error_id="4711", title=title, first_seen="2026-12-08T09:58:00Z", frames=frames
    ).model_copy(update=kw)


def test_a_sentry_error_is_its_issue_id() -> None:
    assert error_signature("mobile-app", "sentry", event()) == "mobile-app:sentry:4711"


def test_without_sentry_it_is_the_exception_type_and_the_crash_site() -> None:
    assert (
        error_signature("assistant", "elastic", event())
        == "assistant:KeyError@src/answer.ts:lookup"
    )


def test_the_value_and_the_line_number_do_not_change_the_signature() -> None:
    moved = event("KeyError: 'q-99' in lookup")
    moved.frames[-1] = moved.frames[-1].model_copy(update={"line": 80})
    assert error_signature("a", "elastic", moved) == error_signature("a", "elastic", event())


def test_another_service_or_exception_or_function_is_another_error() -> None:
    base = error_signature("a", "elastic", event())
    assert error_signature("b", "elastic", event()) != base
    assert error_signature("a", "elastic", event("TypeError: x")) != base
    other = event()
    other.frames[-1] = other.frames[-1].model_copy(update={"function": "other"})
    assert error_signature("a", "elastic", other) != base


@pytest.mark.parametrize("title", ["", "no colon here", ":weird"])
def test_odd_titles_still_give_a_signature(title: str) -> None:
    assert error_signature("a", "elastic", event(title)) is not None


def test_with_no_in_app_frame_and_no_sentry_there_is_nothing_to_compare() -> None:
    assert error_signature("a", "elastic", event(frames=[])) is None
