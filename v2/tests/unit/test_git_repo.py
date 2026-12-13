"""The git wrappers, run for real against a small repo built in a temp folder."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from adlc.evidence.git import (
    GitError,
    blame_line,
    deploy_tags,
    read_code,
    recent_commits,
    run_git,
)
from tests.gitrepo import Repo, make_repo

NOW_MINUS_14 = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)  # "now" is 8 Dec 2026


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return make_repo(tmp_path)


# --- recent_commits ----------------------------------------------------------------


async def test_only_commits_of_those_files_in_the_last_14_days_newest_first(repo: Repo) -> None:
    r, sha = repo
    commits = await recent_commits(r, sha["c5"], ["src/answer.ts"], NOW_MINUS_14)
    assert [c.sha for c in commits] == [sha["c5"], sha["c4"], sha["c3"]]
    assert commits[1].message == "rework line 8"
    assert commits[1].author == "Dana Dev"
    assert commits[1].files == ["src/answer.ts"]


async def test_commits_after_the_pinned_sha_are_not_included(repo: Repo) -> None:
    r, sha = repo
    commits = await recent_commits(r, sha["c4"], ["src/answer.ts"], NOW_MINUS_14)
    assert [c.sha for c in commits] == [sha["c4"], sha["c3"]]


async def test_a_file_that_nobody_touched_recently_gives_nothing(repo: Repo) -> None:
    r, sha = repo
    assert await recent_commits(r, sha["c5"], ["src/other.ts"], NOW_MINUS_14) == []


async def test_an_older_window_finds_older_commits(repo: Repo) -> None:
    r, sha = repo
    since = datetime(2026, 10, 15, tzinfo=UTC)
    commits = await recent_commits(r, sha["c5"], ["src/other.ts"], since)
    assert [c.sha for c in commits] == [sha["c2"]]


async def test_no_files_means_no_commits_and_no_git_call(repo: Repo) -> None:
    r, sha = repo
    assert await recent_commits(r, sha["c5"], [], NOW_MINUS_14) == []


async def test_an_option_looking_file_name_is_only_a_file_name(repo: Repo, tmp_path: Path) -> None:
    r, sha = repo
    target = tmp_path / "pwned.txt"
    assert await recent_commits(r, sha["c5"], [f"--output={target}"], NOW_MINUS_14) == []
    assert not target.exists()


# --- sha checking --------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["main", "v1.3", "--output=x", "", "abc", "HEAD~1", "a" * 41])
async def test_only_a_hex_sha_may_be_a_revision(bad: str, repo: Repo) -> None:
    r, _ = repo
    with pytest.raises(ValueError):
        await recent_commits(r, bad, ["src/answer.ts"], NOW_MINUS_14)
    with pytest.raises(ValueError):
        await blame_line(r, bad, "src/answer.ts", 1)
    with pytest.raises(ValueError):
        await read_code(r, bad, "src/answer.ts", 1)


# --- deploy_tags -----------------------------------------------------------------------


async def test_the_last_three_deploy_tags_newest_first(repo: Repo) -> None:
    r, _ = repo
    assert await deploy_tags(r) == ["v1.3", "v1.2", "v1.1"]


async def test_the_number_and_the_pattern_can_change(repo: Repo) -> None:
    r, _ = repo
    assert await deploy_tags(r, n=1) == ["v1.3"]
    assert await deploy_tags(r, pattern="v1.[01]") == ["v1.1", "v1.0"]
    assert await deploy_tags(r, pattern="release-*") == []


# --- blame_line ------------------------------------------------------------------------


async def test_blame_names_the_commit_that_last_changed_the_line(repo: Repo) -> None:
    r, sha = repo
    five = await blame_line(r, sha["c5"], "src/answer.ts", 5)
    eight = await blame_line(r, sha["c5"], "src/answer.ts", 8)
    one = await blame_line(r, sha["c5"], "src/answer.ts", 1)
    assert five is not None and eight is not None and one is not None
    assert (five.sha, five.message) == (sha["c3"], "fix line 5")
    assert (eight.sha, eight.author) == (sha["c4"], "Dana Dev")
    assert one.sha == sha["c1"]
    assert five.files == ["src/answer.ts"]
    assert five.date == "2026-12-01T10:00:00+00:00"


async def test_blame_is_pinned_to_the_sha_not_to_the_latest_code(repo: Repo) -> None:
    r, sha = repo
    at_c3 = await blame_line(r, sha["c3"], "src/answer.ts", 8)
    assert at_c3 is not None
    assert at_c3.sha == sha["c1"]  # line 8 had not been reworked yet


async def test_blame_on_a_missing_file_or_a_line_past_the_end_gives_none(repo: Repo) -> None:
    r, sha = repo
    assert await blame_line(r, sha["c5"], "src/nope.ts", 1) is None
    assert await blame_line(r, sha["c5"], "src/answer.ts", 99) is None


# --- read_code ---------------------------------------------------------------------------


async def test_code_is_read_as_it_was_at_the_sha(repo: Repo) -> None:
    r, sha = repo
    old = await read_code(r, sha["c1"], "src/answer.ts", 5, radius=1)
    new = await read_code(r, sha["c5"], "src/answer.ts", 5, radius=1)
    assert old is not None and new is not None
    assert old.text == "line 4\nline 5\nline 6"
    assert new.text == "line 4\nline 5 fixed\nline 6"
    assert (new.start, new.end) == (4, 6)


async def test_a_missing_file_gives_none(repo: Repo) -> None:
    r, sha = repo
    assert await read_code(r, sha["c5"], "src/nope.ts", 1) is None


# --- run_git ---------------------------------------------------------------------------------


async def test_a_git_failure_raises_git_error_with_the_message(tmp_path: Path) -> None:
    with pytest.raises(GitError, match="not a git repository"):
        await run_git(tmp_path, "log")


async def test_a_slow_git_is_stopped(repo: Repo) -> None:
    r, _ = repo
    with pytest.raises(GitError, match="took more than"):
        await run_git(r, "log", timeout=0.0)
