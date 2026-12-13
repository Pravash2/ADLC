"""A sandbox in a temporary folder on this machine. (step 7.2)

It protects the ORIGINAL repo from changes. It is NOT a security boundary: commands run as you,
with your network. It is for our own tests and fixtures. Untrusted code goes in the Docker box.
"""

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from adlc.sandbox.base import NOT_FOUND, TIMED_OUT, CommandResult, UnknownCommand

# never copied into the box: history, secrets and installed packages
IGNORED = (".git", ".env", ".env.*", ".venv", "node_modules", "__pycache__")


def box_env(home: Path) -> dict[str, str]:
    """The ONLY variables a command in the box sees. Not os.environ: that has our secrets."""
    return {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",  # no __pycache__ in the diff
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "adlc",
        "GIT_AUTHOR_EMAIL": "adlc@localhost",
        "GIT_COMMITTER_NAME": "adlc",
        "GIT_COMMITTER_EMAIL": "adlc@localhost",
    }


def git(repo: Path, env: Mapping[str, str], *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", f"core.hooksPath={os.devnull}", *args],
        env=dict(env),
        capture_output=True,
        check=True,
    )
    return done.stdout.decode("utf-8", errors="replace")


def baseline(repo: Path, env: Mapping[str, str]) -> None:
    """Make the copy a fresh git repo with one commit, so diff() has something to compare to."""
    git(repo, env, "init", "-q", "-b", "main")
    git(repo, env, "add", "-A", "-f")  # -f: even ignored files, so no change can hide
    git(repo, env, "commit", "-q", "--allow-empty", "-m", "baseline")


class LocalSandbox:
    def __init__(
        self,
        path: Path,
        commands: Mapping[str, list[str]],
        env: Mapping[str, str],
        timeout: float,
    ) -> None:
        self._path = path
        self._commands = commands
        self._env = env
        self._timeout = timeout

    @property
    def path(self) -> Path:
        return self._path

    def run(self, name: str) -> CommandResult:
        """Run the catalog command called `name` inside the box.

        No shell and only our variables. A failing command is a normal result: TIMED_OUT if it
        ran too long, NOT_FOUND if the program is not installed.
        """
        if name not in self._commands:
            raise UnknownCommand(name)
        try:
            done = subprocess.run(
                self._commands[name],
                cwd=self._path,
                env=dict(self._env),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
            )
        except subprocess.TimeoutExpired:
            return CommandResult(TIMED_OUT, f"{name} took more than {self._timeout:g}s")
        except FileNotFoundError as error:
            return CommandResult(NOT_FOUND, str(error))
        return CommandResult(done.returncode, done.stdout)

    def diff(self) -> str:
        git(self._path, self._env, "add", "-A")
        return git(self._path, self._env, "diff", "--cached", "--no-ext-diff", "--no-textconv")


@contextmanager
def local_sandbox(
    repo: Path, commands: Mapping[str, list[str]], timeout: float = 600.0
) -> Iterator[LocalSandbox]:
    """`with local_sandbox(repo, commands) as box:` - a copy that is deleted afterwards.

    The folder is removed after normal exit, after an error in the `with` body, and when the
    copy itself fails. Symlinks are copied as links.
    """
    root = Path(tempfile.mkdtemp(prefix="adlc-box-"))
    try:
        work, home = root / "work", root / "home"
        home.mkdir()
        shutil.copytree(repo, work, symlinks=True, ignore=shutil.ignore_patterns(*IGNORED))
        env = box_env(home)
        baseline(work, env)
        yield LocalSandbox(work, commands, env, timeout)
    finally:
        shutil.rmtree(root, ignore_errors=True)
