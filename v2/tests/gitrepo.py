"""A small real git repo for tests, built in a temp folder with fixed dates and author."""

import os
import subprocess
from pathlib import Path

Repo = tuple[Path, dict[str, str]]  # the repo folder, and the sha of each commit by name


def git(repo: Path, *args: str, when: str | None = None) -> str:
    env = os.environ | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Dana Dev",
        "GIT_AUTHOR_EMAIL": "dana@example.com",
        "GIT_COMMITTER_NAME": "Dana Dev",
        "GIT_COMMITTER_EMAIL": "dana@example.com",
    }
    if when:
        env |= {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    done = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, env=env, capture_output=True, text=True
    )
    return done.stdout.strip()


def commit(repo: Path, message: str, when: str, files: dict[str, str]) -> str:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-m", message, when=when)
    return git(repo, "rev-parse", "HEAD")


def numbered(changes: dict[int, str] | None = None) -> str:
    changes = changes or {}
    return "\n".join(changes.get(n, f"line {n}") for n in range(1, 11)) + "\n"


def make_repo(tmp_path: Path) -> Repo:
    """c1 (1 Oct) c2 (20 Nov) c3 (1 Dec) c4 (5 Dec) c5 (7 Dec); tags on c1..c4 and one odd tag."""
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    answer, other = "src/answer.ts", "src/other.ts"
    fixed = {5: "line 5 fixed"}
    sha = {}
    sha["c1"] = commit(
        r, "initial", "2026-10-01T10:00:00+00:00", {answer: numbered(), other: "o\n"}
    )
    git(r, "tag", "v1.0")
    sha["c2"] = commit(r, "touch other", "2026-11-20T10:00:00+00:00", {other: "o2\n"})
    git(r, "tag", "v1.1")
    sha["c3"] = commit(r, "fix line 5", "2026-12-01T10:00:00+00:00", {answer: numbered(fixed)})
    git(r, "tag", "v1.2")
    sha["c4"] = commit(
        r,
        "rework line 8",
        "2026-12-05T10:00:00+00:00",
        {answer: numbered(fixed | {8: "line 8 reworked"})},
    )
    git(r, "tag", "v1.3")
    sha["c5"] = commit(
        r,
        "later change",
        "2026-12-07T10:00:00+00:00",
        {answer: numbered(fixed | {8: "line 8 reworked", 2: "two"})},
    )
    git(r, "tag", "nightly")
    return r, sha
