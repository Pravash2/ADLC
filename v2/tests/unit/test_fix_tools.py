"""The rules of the fix tools (step 7.6), run on the host against a throwaway repo."""

import sys
from pathlib import Path

import pytest

from adlc.fix.toolchains import PYTHON
from adlc.fix.tools import (
    Catalog,
    path_refusal,
    run_lint,
    run_tests,
    tool_refusal,
)

CATALOG = Catalog(
    test_command=(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"),
    lint_command=(sys.executable, "-m", "ruff", "check", "--no-cache", "."),
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "work"
    (root / "tests").mkdir(parents=True)
    (root / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (root / "other.py").write_text("X = 1\n")
    (root / "tests" / "test_calc.py").write_text(
        "import sys\nsys.path.insert(0, '.')\nfrom calc import add\n\n\n"
        "def test_add():\n    assert add(1, 2) == 3\n"
    )
    (root / "tests" / "test_other.py").write_text("def test_other():\n    assert False\n")
    (tmp_path / "secret.txt").write_text("outside")
    (root / "link").symlink_to(tmp_path)
    return root


@pytest.mark.parametrize("path", ["calc.py", "new/file.py", ".github/ci.yml", "a/../calc.py"])
def test_paths_inside_the_repo_are_allowed(repo: Path, path: str) -> None:
    assert path_refusal(path, repo) is None
    assert path_refusal(str(repo / path), repo) is None


@pytest.mark.parametrize(
    "path",
    ["../secret.txt", "/etc/passwd", "/proc/self/environ", "link/secret.txt", "tests/../../x",
     ".git/config", "sub/.git/hooks/pre-commit", ".git"],
)  # fmt: skip
def test_paths_outside_or_in_git_are_refused(repo: Path, path: str) -> None:
    assert path_refusal(path, repo)


def test_a_folder_with_a_similar_name_is_outside(repo: Path) -> None:
    assert path_refusal(str(repo) + "-evil/x", repo)


def test_a_root_reached_through_a_link_still_works(repo: Path, tmp_path: Path) -> None:
    (tmp_path / "alias").symlink_to(repo)
    assert path_refusal("calc.py", tmp_path / "alias") is None


def test_related_tests_by_name() -> None:
    related_tests = PYTHON.related_tests
    tests = ["tests/test_calc.py", "tests/unit/test_calc.py", "tests/test_other.py"]
    assert related_tests(["src/calc.py"], tests) == [
        "tests/test_calc.py",
        "tests/unit/test_calc.py",
    ]
    assert related_tests(["tests/test_other.py"], tests) == ["tests/test_other.py"]
    assert related_tests(["README.md", "calc.txt", "nothing.py"], tests) == []
    assert related_tests(["other.py", "tests/test_other.py"], tests) == ["tests/test_other.py"]


@pytest.mark.parametrize("name", ["Bash", "WebFetch", "WebSearch", "Agent", "mcp__evil__run"])
def test_unnamed_tools_are_refused(repo: Path, name: str) -> None:
    assert tool_refusal(name, {"command": "ls"}, repo)


def test_file_tools_are_checked_by_their_path(repo: Path) -> None:
    assert tool_refusal("Read", {"file_path": "calc.py"}, repo) is None
    assert tool_refusal("Grep", {"pattern": "x"}, repo) is None
    assert tool_refusal("Glob", {"pattern": "**/*.py"}, repo) is None
    assert tool_refusal("mcp__adlc__run_tests", {"files": []}, repo) is None
    assert tool_refusal("Write", {"file_path": "../x"}, repo)
    assert tool_refusal("Edit", {"file_path": ".git/config"}, repo)
    assert tool_refusal("Grep", {"pattern": "x", "path": "/etc"}, repo)
    assert tool_refusal("Glob", {"pattern": "/etc/*"}, repo)
    assert tool_refusal("Glob", {"pattern": "../*"}, repo)
    assert tool_refusal("Read", {"file_path": 3}, repo)


def test_only_the_related_tests_run(repo: Path) -> None:
    # test_other.py fails on purpose: it must not run when only calc.py changed
    outcome = run_tests([str(repo / "calc.py")], CATALOG, repo)
    assert outcome.ok, outcome.text
    assert "1 passed" in outcome.text


def test_a_failing_related_test_is_reported(repo: Path) -> None:
    outcome = run_tests(["other.py"], CATALOG, repo)
    assert not outcome.ok
    assert "1 failed" in outcome.text


def test_network_tests_are_skipped_not_failed(repo: Path) -> None:
    catalog = Catalog(CATALOG.test_command, CATALOG.lint_command, ("tests/test_other.py",))
    outcome = run_tests(["other.py"], catalog, repo)
    assert outcome.ok, outcome.text


def test_no_matching_test_is_not_a_pass(repo: Path) -> None:
    (repo / "lonely.py").write_text("X = 1\n")
    outcome = run_tests(["lonely.py"], CATALOG, repo)
    assert not outcome.ok
    assert "write tests/" in outcome.text


@pytest.mark.parametrize("files", [["../secret.txt"], ["--help"], ["missing.py"], [7]])
def test_bad_file_lists_are_refused(repo: Path, files: list[object]) -> None:
    assert not run_tests(files, CATALOG, repo).ok
    assert not run_lint(files, CATALOG, repo).ok


def test_a_file_named_like_an_option_is_refused(repo: Path) -> None:
    (repo / "-x.py").write_text("")
    assert "may not start" in run_tests(["-x.py"], CATALOG, repo).text


def test_the_tests_do_not_see_our_env(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder")
    (repo / "env.py").write_text("")
    (repo / "tests" / "test_env.py").write_text(
        "import os\n\n\ndef test_env():\n    assert 'ANTHROPIC_API_KEY' not in os.environ\n"
    )
    outcome = run_tests(["env.py"], CATALOG, repo)
    assert outcome.ok, outcome.text


def test_lint_checks_only_the_given_files(repo: Path) -> None:
    (repo / "bad.py").write_text("import os\n")
    assert run_lint(["calc.py"], CATALOG, repo).ok
    assert not run_lint(["bad.py"], CATALOG, repo).ok
    assert run_lint([], CATALOG, repo).ok
