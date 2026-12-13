from typing import Any

import pytest
from pydantic import ValidationError

from adlc.core.models import (
    Attempt,
    ErrorEvent,
    EvidencePack,
    GateAnswer,
    PullRequest,
    RootCause,
    StackFrame,
    Ticket,
    Triage,
)


def good() -> dict[str, Any]:
    return {
        "summary": "Header reads route params before they load",
        "evidence": [{"claim": "params are undefined here", "file": "src/Header.tsx", "line": 12}],
        "ruled_out": ["network error"],
        "fix_plan": "Show a default title until the params arrive",
        "files_to_change": ["src/Header.tsx"],
        "confidence": "high",
    }


def test_good_root_cause_round_trips_through_json() -> None:
    cause = RootCause.model_validate(good())
    assert RootCause.model_validate_json(cause.model_dump_json()) == cause


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("summary", "too short"),
        ("confidence", "sure"),
        ("evidence", []),
        ("files_to_change", []),
        ("extra_key", 1),
    ],
)
def test_bad_root_cause_is_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError) as caught:
        RootCause.model_validate(good() | {field: value})
    assert [e["loc"] for e in caught.value.errors()] == [(field,)]


def test_evidence_line_starts_at_one() -> None:
    data = good()
    data["evidence"][0]["line"] = 0
    with pytest.raises(ValidationError) as caught:
        RootCause.model_validate(data)
    assert [e["loc"] for e in caught.value.errors()] == [("evidence", 0, "line")]


def test_ticket_cannot_be_changed() -> None:
    ticket = Ticket(key="MOB-1", summary="App crashes", status="open")
    with pytest.raises(ValidationError, match="frozen"):
        ticket.summary = "something else"


def test_ticket_still_rejects_unknown_keys() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        Ticket.model_validate({"key": "MOB-1", "summary": "x", "status": "open", "sumary": "x"})


def test_triage_rejects_an_unknown_bug_class() -> None:
    data = {
        "bug_class": "ui",
        "service": "mobile-app",
        "can_handle": True,
        "reason": "a crash",
    }
    with pytest.raises(ValidationError) as caught:
        Triage.model_validate(data)
    assert [e["loc"] for e in caught.value.errors()] == [("bug_class",)]


def event() -> ErrorEvent:
    return ErrorEvent(error_id="E1", title="TypeError", first_seen="2026-12-01T10:00:00Z")


def test_evidence_pack_is_empty_without_frames_or_logs() -> None:
    pack = EvidencePack(base_sha="abc123", event=event())
    assert pack.is_empty
    pack.event.frames.append(StackFrame(file="src/Header.tsx", line=12, function="Header"))
    assert not pack.is_empty


def test_evidence_pack_needs_a_base_sha() -> None:
    with pytest.raises(ValidationError) as caught:
        EvidencePack.model_validate({"event": event().model_dump()})
    assert [e["loc"] for e in caught.value.errors()] == [("base_sha",)]


@pytest.mark.parametrize(
    ("tests_passed", "lint_passed", "violations", "passed"),
    [
        (True, True, [], True),
        (False, True, [], False),
        (True, False, [], False),
        (True, True, ["edited a lockfile"], False),
    ],
)
def test_attempt_passes_only_when_everything_is_clean(
    tests_passed: bool, lint_passed: bool, violations: list[str], passed: bool
) -> None:
    attempt = Attempt(
        number=1,
        stopped="done",
        tests_passed=tests_passed,
        lint_passed=lint_passed,
        violations=violations,
    )
    assert attempt.passed is passed


def test_pull_request_is_a_draft_by_default() -> None:
    assert PullRequest(branch="adlc/MOB-1", title="Fix header", url="prs/MOB-1.md").draft


def test_gate_answer_defaults_and_refuses_unknown_keys() -> None:
    answer = GateAnswer(approve=True, by="sam")
    assert answer.merged is None
    assert answer.note == ""
    with pytest.raises(ValidationError):
        GateAnswer.model_validate({"aprove": True})
