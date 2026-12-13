"""Step 7.9: gitleaks on the added lines. The real tests need scripts/install_gitleaks.sh."""

from pathlib import Path

import pytest

from adlc.core.config import load_config
from adlc.guards.diff import parse_diff
from adlc.guards.gitleaks import ROOT, GitleaksError, gitleaks_violations
from adlc.guards.secrets import secret_violations
from tests.unit.test_diff_guard import change

BINARY = load_config().gitleaks
assert BINARY is not None
installed = pytest.mark.skipif(not (ROOT / BINARY).is_file(), reason="gitleaks is not installed")
# Made up, and written in two halves so that no scanner flags this file. Our own simple
# patterns do not know this shape, so finding it proves gitleaks ran.
FAKE = "sk_live_" + "4eC39HqLyjWZpT7dQm8Xv2Ra"


def found(*lines: str) -> list[str]:
    assert BINARY is not None
    return gitleaks_violations(parse_diff(change("app/lookup.py", *lines)), BINARY)


@installed
def test_a_planted_fake_key_is_found_and_not_repeated() -> None:
    line = f'pay = "{FAKE}"'
    assert secret_violations(parse_diff(change("app/lookup.py", line))) == []
    messages = found(line)
    assert messages and "gitleaks: stripe-access-token" in messages[0]
    assert "app/lookup.py" in messages[0] and FAKE not in " ".join(messages)


@installed
def test_an_allow_comment_does_not_hide_it() -> None:
    assert found(f'pay = "{FAKE}"  # gitleaks:allow')


@installed
def test_ordinary_code_passes() -> None:
    assert found("def lookup(key):", '    return TABLE.get(key, "")') == []


def test_a_missing_program_is_an_error_not_a_pass(tmp_path: Path) -> None:
    with pytest.raises(GitleaksError, match="install_gitleaks"):
        gitleaks_violations(parse_diff(change("a.py", "x")), tmp_path / "nothing")


@pytest.mark.parametrize("script", ["exit 1", "exit 10", "echo junk; exit 10", "exit 2"])
def test_a_broken_scanner_is_an_error_not_a_pass(tmp_path: Path, script: str) -> None:
    program = tmp_path / "gitleaks"
    program.write_text(f"#!/bin/sh\ncat > /dev/null\n{script}\n")
    program.chmod(0o755)
    with pytest.raises(GitleaksError):
        gitleaks_violations(parse_diff(change("a.py", "x")), program)
