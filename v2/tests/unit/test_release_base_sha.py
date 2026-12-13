from pathlib import Path

import pytest

from adlc.evidence.git import GitError, resolve_base_sha, tag_for_release
from tests.gitrepo import git, make_repo

# --- tag_for_release -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("release", "pattern", "tag"),
    [
        ("1.4.2", "v*", "v1.4.2"),
        ("1.4.2", "release-*", "release-1.4.2"),
        ("1.4.2", "*", "1.4.2"),
        ("2.0.0-rc.1", "v*", "v2.0.0-rc.1"),
        ("1.4.2+build5", "v*", "v1.4.2+build5"),
    ],
)
def test_the_star_of_the_pattern_becomes_the_release(release: str, pattern: str, tag: str) -> None:
    assert tag_for_release(release, pattern) == tag


@pytest.mark.parametrize(
    "release",
    ["", "--output=x", "-1.4", "1.4 2", "1.4;rm", "1..2", "a/b", "$(whoami)", "x" * 65, "1.4\n2"],
)
def test_a_release_that_is_not_a_plain_version_never_becomes_a_tag(release: str) -> None:
    assert tag_for_release(release, "v*") is None


@pytest.mark.parametrize("pattern", ["v", "v**", "*v*", ""])
def test_a_pattern_without_exactly_one_star_gives_none(pattern: str) -> None:
    assert tag_for_release("1.4.2", pattern) is None


# --- resolve_base_sha -------------------------------------------------------------------------


async def test_a_release_resolves_to_the_full_sha_of_its_tag(tmp_path: Path) -> None:
    r, sha = make_repo(tmp_path)
    assert await resolve_base_sha(r, "1.3", "v*") == sha["c4"]
    assert await resolve_base_sha(r, "1.0", "v*") == sha["c1"]


async def test_an_annotated_tag_resolves_to_the_commit_not_the_tag_object(tmp_path: Path) -> None:
    r, sha = make_repo(tmp_path)
    git(r, "tag", "-a", "v9.0", "-m", "release nine", sha["c2"], when="2026-12-07T10:00:00+00:00")
    assert await resolve_base_sha(r, "9.0") == sha["c2"]


async def test_a_release_that_is_a_commit_sha_resolves_to_that_commit(tmp_path: Path) -> None:
    r, sha = make_repo(tmp_path)
    assert await resolve_base_sha(r, sha["c3"]) == sha["c3"]
    assert await resolve_base_sha(r, sha["c3"][:10]) == sha["c3"]  # a short sha is made whole


async def test_a_release_that_is_not_in_the_repo_gives_none(tmp_path: Path) -> None:
    r, _ = make_repo(tmp_path)
    assert await resolve_base_sha(r, "9.9.9") is None
    assert await resolve_base_sha(r, "deadbeefdead") is None


async def test_a_branch_name_is_not_a_release(tmp_path: Path) -> None:
    r, _ = make_repo(tmp_path)
    assert await resolve_base_sha(r, "main") is None  # a branch moves; a release does not
    assert await resolve_base_sha(r, "HEAD") is None


@pytest.mark.parametrize("release", ["--output=x", "1..2", "$(whoami)", ""])
async def test_odd_release_strings_give_none_and_do_nothing(release: str, tmp_path: Path) -> None:
    r, _ = make_repo(tmp_path)
    assert await resolve_base_sha(r, release) is None


async def test_a_broken_repo_is_an_error_not_a_missing_release(tmp_path: Path) -> None:
    with pytest.raises(GitError):
        await resolve_base_sha(tmp_path / "nope", "1.3")
    with pytest.raises(GitError, match="not a git repository"):
        await resolve_base_sha(tmp_path, "1.3")
