"""Step 7.4 with a real box. Skipped until scripts/build_sandbox.sh has run."""

import subprocess
from pathlib import Path

import pytest

from adlc.core.config import load_config
from adlc.sandbox.base import TIMED_OUT, Sandbox
from adlc.sandbox.docker import LABEL, SandboxError, docker, docker_sandbox
from tests.gitrepo import commit, git
from tests.integration.test_sandbox_image import built

pytestmark = pytest.mark.skipif(not built(), reason="the sandbox image is not built")

APP = "def double(n: int) -> int:\n    return n * 2\n"
TEST = "from app import double\n\n\ndef test_double() -> None:\n    assert double(2) == 4\n"
WHEN = "2026-12-09T10:00:00+00:00"


def image() -> str:
    found = load_config().sandbox_image
    assert found
    return found


def commands(**extra: str) -> dict[str, list[str]]:
    named = {name: ["sh", "-c", script] for name, script in extra.items()}
    return load_config().commands("python") | named


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    sha = commit(root, "start", WHEN, {"app.py": APP, "test_app.py": TEST, "pkg/d.py": "x = 1\n"})
    (root / ".env").write_text("TOKEN=not-committed")
    return root, sha


def leftovers() -> list[bytes]:
    return [
        docker("ps", "-aq", "--filter", f"label={LABEL}"),
        docker("volume", "ls", "-q", "--filter", f"label={LABEL}"),
    ]


def test_tests_and_lint_pass_in_the_box_and_it_is_removed(repo: tuple[Path, str]) -> None:
    with docker_sandbox(*repo, commands(), image()) as box:
        sandbox: Sandbox = box
        tests, lint = sandbox.run("tests"), box.run("lint")
        assert tests.ok, tests.output
        assert "1 passed" in tests.output and lint.ok, lint.output
    assert leftovers() == [b"", b""]


def test_the_box_has_no_network_no_env_file_no_git_and_no_token(
    repo: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JIRA_TOKEN", "fake-token-value")
    look = "id -u; env; ls -a /work; ls /sys/class/net"
    with docker_sandbox(*repo, commands(look=look), image()) as box:
        out = box.run("look").output
    assert out.splitlines()[0] == "1000"
    assert "JIRA_TOKEN" not in out and ".env" not in out.split() and ".git" not in out.split()
    assert "eth0" not in out


def test_removed_even_after_a_crash(repo: tuple[Path, str]) -> None:
    with pytest.raises(RuntimeError), docker_sandbox(*repo, commands(), image()):
        raise RuntimeError("boom")
    assert leftovers() == [b"", b""]


def test_removed_when_the_box_cannot_be_made(repo: tuple[Path, str]) -> None:
    with (
        pytest.raises(SandboxError),
        docker_sandbox(*repo, commands(), "sha256:" + "0" * 64),
    ):
        pass
    assert leftovers() == [b"", b""]


def test_a_slow_command_gives_124_and_stops_inside_the_box(repo: tuple[Path, str]) -> None:
    count = "grep -l '^sleep.30' /proc/[0-9]*/cmdline 2>/dev/null | wc -l"
    both = commands(slow="sleep 30", count=count)
    with docker_sandbox(*repo, both, image(), timeout=2) as box:
        assert box.run("slow").exit_code == TIMED_OUT
        assert box.run("count").output.strip() == "0"


def test_the_diff_shows_every_change_and_the_original_is_untouched(
    repo: tuple[Path, str],
) -> None:
    edit = "sed -i 's/n \\* 2/n * 3/' app.py && echo 'y = 2' > new.py && rm pkg/d.py"
    with docker_sandbox(*repo, commands(edit=edit), image()) as box:
        assert box.diff() == ""
        assert box.run("edit").ok
        diff = box.diff()
    assert "+    return n * 3" in diff and "+y = 2" in diff and "-x = 1" in diff
    assert (repo[0] / "app.py").read_text() == APP
    assert git(repo[0], "status", "--short") == "?? .env"


def test_a_git_folder_made_in_the_box_cannot_hide_a_change(repo: tuple[Path, str]) -> None:
    hide = (
        "echo 'z = 3' >> app.py && git init -q && git config user.email a@b && "
        "git config user.name a && git add -A && git commit -qm hide"
    )
    with docker_sandbox(*repo, commands(hide=hide), image()) as box:
        assert box.run("hide").ok
        assert "+z = 3" in box.diff()


def test_a_repo_inside_a_new_folder_cannot_hide_its_files(repo: tuple[Path, str]) -> None:
    nest = (
        "mkdir extra && cd extra && echo 'w = 4' > hidden.py && git init -q && "
        "git config user.email a@b && git config user.name a && git add -A && git commit -qm x"
    )
    with docker_sandbox(*repo, commands(nest=nest), image()) as box:
        assert box.run("nest").ok
        assert "+w = 4" in box.diff()


def test_a_link_pointing_out_of_the_box_is_refused(repo: tuple[Path, str]) -> None:
    with docker_sandbox(*repo, commands(link="ln -s /etc/passwd leak"), image()) as box:
        assert box.run("link").ok
        with pytest.raises(SandboxError, match="unsafe"):
            box.diff()


def test_the_box_stops_by_itself_at_the_wall_clock(repo: tuple[Path, str]) -> None:
    with docker_sandbox(*repo, commands(), image(), wall_seconds=3) as box:
        done = subprocess.run(["docker", "wait", box.name], capture_output=True, timeout=60)
        assert done.returncode == 0
        assert not box.run("tests").ok
