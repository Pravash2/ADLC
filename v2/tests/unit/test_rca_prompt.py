import pytest
from pydantic import ValidationError

from adlc.core.config import PromptModule, load_config
from adlc.privacy.defang import SYSTEM_RULE
from adlc.rca.prompt import BASE_SYSTEM, build_system, module_note, pick_module

MODULES = {
    "code": PromptModule(version=3, text="  Check every lookup for a missing key.  \n"),
}


def test_without_a_module_the_prompt_is_the_base_prompt_byte_for_byte() -> None:
    assert build_system(None) == BASE_SYSTEM
    assert build_system() == BASE_SYSTEM.encode().decode()


def test_a_module_is_added_after_the_base_prompt_and_the_base_is_untouched() -> None:
    prompt = build_system(MODULES["code"])
    assert prompt.startswith(BASE_SYSTEM)
    assert prompt.endswith(
        "Extra advice for this class of bug:\nCheck every lookup for a missing key."
    )


def test_the_base_prompt_carries_the_safety_rule_and_the_answer_schema() -> None:
    assert SYSTEM_RULE in BASE_SYSTEM
    for field in ("summary", "evidence", "ruled_out", "fix_plan", "files_to_change", "confidence"):
        assert f'"{field}"' in BASE_SYSTEM


def test_the_base_prompt_is_stable_between_builds() -> None:
    assert build_system(None) == build_system(None)  # sorted schema keys: nothing random in it


def test_pick_module_matches_by_bug_class() -> None:
    assert pick_module(MODULES, "code") is MODULES["code"]
    assert pick_module(MODULES, "config") is None
    assert pick_module({}, "code") is None


def test_the_note_has_the_bug_class_and_the_version_or_nothing() -> None:
    assert module_note("code", MODULES["code"]) == {"bug_class": "code", "version": 3}
    assert module_note("code", None) is None


def test_the_shipped_config_has_no_modules_yet() -> None:
    assert load_config().prompt_modules == {}


def test_modules_in_the_config_are_checked() -> None:
    config = load_config().model_copy(update={"prompt_modules": MODULES})
    assert config.prompt_modules["code"].version == 3
    with pytest.raises(ValidationError):
        PromptModule(version=0, text="x")  # a version starts at 1
    with pytest.raises(ValidationError):
        PromptModule(version=1, text="")
    with pytest.raises(ValidationError):
        PromptModule(version=1, text="x", extra="no")  # type: ignore[call-arg]
