"""Editing adlc.yaml from the dashboard: only listed fields, nothing else in the file moves."""

import shutil
from pathlib import Path

import pytest

from adlc.api.settings_edit import Change, check, save
from adlc.core.config import load_config

REAL = Path(__file__).parents[2] / "config" / "adlc.yaml"


@pytest.fixture
def config_file(tmp_path: Path) -> Path:
    copy = tmp_path / "adlc.yaml"
    shutil.copy(REAL, copy)
    return copy


def changed_lines(before: str, after: str) -> list[tuple[str, str]]:
    return [(a, b) for a, b in zip(before.splitlines(), after.splitlines(), strict=False) if a != b]


def test_only_the_changed_value_moves_and_its_comment_stays(config_file: Path) -> None:
    before = config_file.read_text()
    checked = check(config_file, [Change(path=["approvers"], value=["sam", "alex"])])
    assert checked.problems == []
    save(config_file, checked)
    after = config_file.read_text()
    assert len(after.splitlines()) == len(before.splitlines())
    [(old, new)] = changed_lines(before, after)
    assert new.startswith('approvers: ["sam", "alex"] # who may approve a gate')
    assert load_config(config_file).approvers == ["sam", "alex"]


def test_money_stays_an_exact_quoted_decimal(config_file: Path) -> None:
    save(config_file, check(config_file, [Change(path=["caps", "day_usd"], value="30.5")]))
    assert '  day_usd: "30.5"' in config_file.read_text()
    assert str(load_config(config_file).caps.day_usd) == "30.5"


def test_a_missing_key_is_added_inside_its_project(config_file: Path) -> None:
    change = Change(path=["services", "trinet-assistant", "accept_reports"], value=True)
    checked = check(config_file, [change])
    assert checked.diff == [{"path": change.path, "old": None, "new": True}]
    save(config_file, checked)
    assert load_config(config_file).services["trinet-assistant"].accept_reports is True


def test_a_list_command_is_replaced_whole(config_file: Path) -> None:
    path = ["services", "mobile-app", "lint_command"]
    save(config_file, check(config_file, [Change(path=path, value=["eslint", "."])]))
    assert load_config(config_file).services["mobile-app"].lint_command == ["eslint", "."]


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (
            Change(path=["models", "fix", "model"], value="x"),
            "cannot be changed from the dashboard",
        ),
        (Change(path=["services", "nope", "target_branch"], value="x"), "cannot be changed"),
        (Change(path=["caps", "run_usd"], value="lots"), "must be an amount like 2.05"),
        (Change(path=["gate_timeout_days"], value="two"), "must be a whole number"),
        (Change(path=["mode"], value="yolo"), "unknown mode"),
        (Change(path=["services", "mobile-app", "test_command"], value=[]), "needs at least"),
        (Change(path=["caps", "run_usd"], value="0.10"), "rca_usd + fix_usd is more than run_usd"),
    ],
)
def test_bad_changes_are_refused_with_a_reason(
    config_file: Path, change: Change, problem: str
) -> None:
    checked = check(config_file, [change])
    assert any(problem in p for p in checked.problems), checked.problems
    with pytest.raises(ValueError):
        save(config_file, checked)
    assert config_file.read_text() == REAL.read_text()  # nothing was written


def test_the_same_value_is_no_change(config_file: Path) -> None:
    current = load_config(config_file).caps.day_usd
    assert check(config_file, [Change(path=["caps", "day_usd"], value=str(current))]).diff == []
