import pytest

from adlc.core.models import Triage
from adlc.graph.state import EXITS
from adlc.graph.triage import triage_exit

KNOWN = {"mobile-app", "assistant"}


def triage(**changes: object) -> Triage:
    base = {
        "bug_class": "code",
        "service": "mobile-app",
        "can_handle": True,
        "reason": "stub reason",
    }
    return Triage.model_validate(base | changes)


def test_a_plain_code_bug_in_a_known_service_goes_on() -> None:
    assert triage_exit(triage(), KNOWN) is None


@pytest.mark.parametrize("bug_class", ["config", "data", "infra", "unknown"])
def test_anything_but_a_code_bug_is_handed_back(bug_class: str) -> None:
    assert triage_exit(triage(bug_class=bug_class), KNOWN) == "not_code_bug"


def test_a_bug_the_model_says_we_cannot_handle_is_handed_back() -> None:
    assert triage_exit(triage(can_handle=False), KNOWN) == "not_code_bug"


def test_an_unknown_service_is_handed_back() -> None:
    assert triage_exit(triage(service="billing"), KNOWN) == "not_code_bug"


def test_a_native_crash_is_handed_back_with_its_own_reason() -> None:
    assert triage_exit(triage(native_crash=True), KNOWN) == "native_crash"


def test_a_visual_only_bug_is_handed_back_with_its_own_reason() -> None:
    assert triage_exit(triage(visual_only=True), KNOWN) == "visual_only"


def test_the_specific_reason_wins_over_the_general_one() -> None:
    # not a code bug AND a native crash: the human gets the more useful message
    assert triage_exit(triage(bug_class="infra", native_crash=True), KNOWN) == "native_crash"


def test_a_prompt_bug_does_not_stop_the_run_here() -> None:
    assert triage_exit(triage(service="assistant", prompt_bug=True), KNOWN) is None


def test_every_reason_it_can_return_has_a_message() -> None:
    for changes in (
        {"native_crash": True},
        {"visual_only": True},
        {"can_handle": False},
    ):
        reason = triage_exit(triage(**changes), KNOWN)
        assert reason in EXITS


def test_old_triage_json_without_the_new_facts_still_loads() -> None:
    old = {
        "bug_class": "code",
        "service": "mobile-app",
        "can_handle": True,
        "reason": "old one",
    }
    assert Triage.model_validate(old).native_crash is False
