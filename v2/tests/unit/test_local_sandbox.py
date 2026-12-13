"""Step 7.2: a throwaway copy of a repo that runs only the commands we named."""

import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path

import pytest

from adlc.core.config import load_config
from adlc.sandbox.base import NOT_FOUND, TIMED_OUT, Sandbox, UnknownCommand
from adlc.sandbox.local import local_sandbox

APP = "def double(n: int) -> int:\n    return n * 2\n"
TEST = "from app import double\n\n\ndef test_double() -> None:\n    assert double(2) == 4\n"


def python(code: str, *args: str) -> list[str]:
    return [sys.executable, "-c", code, *args]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "app.py").write_text(APP)
    (root / "test_app.py").write_text(TEST)
    (root / "pkg" / "deep.py").write_text("x = 1\n")
    return root


@pytest.fixture
def boxes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where temporary folders are made during the test, so we can see what is left."""
    folder = tmp_path / "boxes"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


def snapshot(folder: Path) -> Mapping[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


# --- the copy -----------------------------------------------------------------------------------


def test_the_repo_tests_and_lint_pass_in_the_box(repo: Path) -> None:
    with local_sandbox(repo, load_config().commands()) as box:
        tests, lint = box.run("tests"), box.run("lint")
    assert tests.ok and "1 passed" in tests.output
    assert lint.ok, lint.output


def test_the_box_is_a_copy_and_the_original_is_untouched(repo: Path) -> None:
    before = snapshot(repo)
    with local_sandbox(repo, {}) as box:
        sandbox: Sandbox = box  # mypy: LocalSandbox fits the Protocol
        assert sandbox.path != repo
        assert (box.path / "pkg" / "deep.py").read_text() == "x = 1\n"
        (box.path / "app.py").write_text("broken(")
        (box.path / "new.py").write_text("y = 2\n")
    assert snapshot(repo) == before


def test_the_box_is_gone_afterwards(repo: Path, boxes: Path) -> None:
    with local_sandbox(repo, {}) as box:
        assert box.path.is_dir()
    assert not box.path.exists() and list(boxes.iterdir()) == []


def test_the_box_is_gone_after_a_crash(repo: Path, boxes: Path) -> None:
    with pytest.raises(RuntimeError, match="boom"), local_sandbox(repo, {}):
        raise RuntimeError("boom")
    assert list(boxes.iterdir()) == []


def test_nothing_is_left_when_the_copy_itself_fails(tmp_path: Path, boxes: Path) -> None:
    with pytest.raises(FileNotFoundError), local_sandbox(tmp_path / "no-such-repo", {}):
        pass
    assert list(boxes.iterdir()) == []


def test_secrets_history_and_packages_are_not_copied(repo: Path) -> None:
    for name in (".env", ".env.local", ".git/config", "node_modules/x/i.js", ".venv/bin/python"):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("secret")
    with local_sandbox(repo, {}) as box:
        for name in (".env", ".env.local", "node_modules", ".venv"):
            assert not (box.path / name).exists(), name
        assert "secret" not in (box.path / ".git" / "config").read_text()


def test_a_symlink_stays_a_link_and_is_not_followed(repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "private.txt"
    outside.write_text("private")
    (repo / "link.txt").symlink_to(outside)
    with local_sandbox(repo, {}) as box:
        assert (box.path / "link.txt").is_symlink()


# --- running commands -----------------------------------------------------------------------


def test_only_named_commands_can_run(repo: Path) -> None:
    with local_sandbox(repo, {"tests": python("pass")}) as box:
        for name in ("lint", "rm -rf /", ""):
            with pytest.raises(UnknownCommand):
                box.run(name)


def test_the_command_runs_inside_the_box(repo: Path) -> None:
    with local_sandbox(repo, {"where": python("import os; print(os.getcwd())")}) as box:
        printed = box.run("where").output.strip()
        assert Path(printed).resolve() == box.path.resolve()


def test_there_is_no_shell(repo: Path) -> None:
    echo = python("import sys; print(sys.argv[1])", "$HOME; echo hacked")
    with local_sandbox(repo, {"echo": echo}) as box:
        assert box.run("echo").output.strip() == "$HOME; echo hacked"


def test_our_environment_does_not_reach_the_box(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JIRA_TOKEN", "fake-token-value")
    show = python("import os; print(sorted(os.environ)); print(os.environ['HOME'])")
    with local_sandbox(repo, {"env": show}) as box:
        output = box.run("env").output
        assert "JIRA_TOKEN" not in output
        assert str(box.path.parent) in output  # HOME is inside the box, not yours


def test_a_failing_command_is_a_result_with_both_streams(repo: Path) -> None:
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    with local_sandbox(repo, {"fail": python(code)}) as box:
        result = box.run("fail")
    assert (result.exit_code, result.ok) == (3, False)
    assert "out" in result.output and "err" in result.output


def test_bytes_that_are_not_text_do_not_crash_the_run(repo: Path) -> None:
    code = "import sys; sys.stdout.buffer.write(b'a\\xff b')"
    with local_sandbox(repo, {"bin": python(code)}) as box:
        result = box.run("bin")
    assert result.ok and result.output.startswith("a")


def test_a_command_that_takes_too_long_gives_124(repo: Path) -> None:
    with local_sandbox(repo, {"slow": python("import time; time.sleep(30)")}, timeout=0.5) as box:
        result = box.run("slow")
    assert result.exit_code == TIMED_OUT and not result.ok


def test_a_program_that_is_not_installed_gives_127(repo: Path) -> None:
    with local_sandbox(repo, {"x": ["no-such-program-adlc"]}) as box:
        result = box.run("x")
    assert result.exit_code == NOT_FOUND and "no-such-program-adlc" in result.output


# --- what changed ---------------------------------------------------------------------------


def test_a_new_box_has_an_empty_diff(repo: Path) -> None:
    with local_sandbox(repo, {}) as box:
        assert box.diff() == ""


def test_the_diff_shows_edits_new_files_and_deletes(repo: Path) -> None:
    with local_sandbox(repo, {}) as box:
        (box.path / "app.py").write_text(APP.replace("* 2", "* 3"))
        (box.path / "new.py").write_text("y = 2\n")
        (box.path / "pkg" / "deep.py").unlink()
        diff = box.diff()
    assert "+    return n * 3" in diff and "new.py" in diff and "-x = 1" in diff


def test_a_change_to_a_gitignored_file_still_shows(repo: Path) -> None:
    (repo / ".gitignore").write_text("pkg/\n")
    with local_sandbox(repo, {}) as box:
        (box.path / "pkg" / "deep.py").write_text("x = 99\n")
        assert "+x = 99" in box.diff()
