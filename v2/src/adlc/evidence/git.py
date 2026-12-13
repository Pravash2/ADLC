"""Read history from a local git repo with the `git` command.

The wrappers (run_git, recent_commits, deploy_tags, blame_line, read_code) run git and are
boilerplate. The three parsing functions are pure text-in, model-out, so they are easy to test.

Everything git prints (commit messages, author names, file contents) is outsider text. The
pack is redacted and wrapped before a model sees it; this module only reads.
"""

import asyncio
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from adlc.core.models import CodeSnippet, Commit

RECORD = "\x1e"  # git prints this before each commit in our log format
FIELD = "\x1f"  # and this between the fields of one commit
LOG_FORMAT = "%x1e%H%x1f%aI%x1f%an%x1f%s"  # sha, author date (ISO), author name, subject
SHA = re.compile(r"[0-9a-f]{7,40}")
RELEASE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")  # what a release name may look like
FULL_SHA = re.compile(r"[0-9a-f]{40}")


class GitError(RuntimeError):
    """git exited with an error (bad sha, missing file, not a repo)."""


def check_sha(sha: str) -> str:
    """Only a hex commit id may reach git as a revision. A tag or branch name must be
    resolved to a sha first. This also stops a value like '--output=x' being read as an option.
    """
    if not SHA.fullmatch(sha):
        raise ValueError(f"not a commit sha: {sha!r}")
    return sha


async def run_git(repo: Path, *args: str, timeout: float = 30.0, ok: tuple[int, ...] = (0,)) -> str:
    """Run `git -C repo <args>` without a shell. Return stdout as text. `ok` lists the exit
    codes that are not errors (git grep exits 1 when nothing matches)."""
    env = os.environ | {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    proc = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(repo),
        "-c",
        "core.quotepath=off",  # print non-ASCII file names as they are, not as "\303\251"
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise GitError(f"git {args[0]} took more than {timeout:.0f}s") from None
    if proc.returncode not in ok:
        raise GitError(f"git {args[0]} failed: {err.decode('utf-8', 'replace').strip()}")
    return out.decode("utf-8", errors="replace")


def parse_log(output: str) -> list[Commit]:
    """Turn the text of `git log --name-only --format=LOG_FORMAT` into commits (newest first,
    as git printed them). A piece that is not a whole commit record is skipped, not a crash.
    """
    commits: list[Commit] = []
    for piece in output.split(RECORD):
        header, _, rest = piece.partition("\n")
        parts = header.split(FIELD, 3)
        if len(parts) != 4:
            continue
        sha, date, author, subject = parts
        files = [name for name in rest.split("\n") if name.strip()]
        commits.append(Commit(sha=sha, date=date, author=author, message=subject, files=files))
    return commits


def parse_blame(output: str) -> Commit | None:
    """Turn the text of `git blame -L n,n --porcelain` for ONE line into the commit that last
    changed it. None if the text is not a blame record. `files` is left empty."""
    lines = output.split("\n")
    sha = lines[0].split(" ", 1)[0]
    if not FULL_SHA.fullmatch(sha):
        return None
    author = summary = ""
    seconds: int | None = None
    for text in lines[1:]:
        if text.startswith("\t"):
            break
        if text.startswith("author "):
            author = text.removeprefix("author ")
        elif text.startswith("author-time "):
            try:
                seconds = int(text.removeprefix("author-time "))
            except ValueError:
                return None
        elif text.startswith("summary "):
            summary = text.removeprefix("summary ")
    if seconds is None:
        return None
    date = datetime.fromtimestamp(seconds, UTC).isoformat()
    return Commit(sha=sha, date=date, author=author, message=summary, files=[])


def cut_window(text: str, file: str, line: int, radius: int = 40) -> CodeSnippet | None:
    """The lines from `line - radius` to `line + radius` of `text`, never past either end.
    Lines are counted from 1. None if `line` is not a line of the text."""
    lines = [part.removesuffix("\r") for part in text.split("\n")]
    if lines[-1] == "":
        lines.pop()  # the text ended with a newline: no extra empty last line
    if line < 1 or line > len(lines):
        return None
    start = max(1, line - radius)
    end = min(len(lines), line + radius)
    return CodeSnippet(file=file, start=start, end=end, text="\n".join(lines[start - 1 : end]))


def tag_for_release(release: str, pattern: str) -> str | None:
    """The git tag a release is deployed from: the `*` of the tag pattern becomes the release.
    'v*' and '1.4.2' give 'v1.4.2'. None if the release name is not a plain version-like
    word, or the pattern has not exactly one `*`. The release comes from outside (Sentry),
    so anything odd must never reach git."""
    if pattern.count("*") != 1 or not RELEASE.fullmatch(release) or ".." in release:
        return None
    return pattern.replace("*", release)


async def recent_commits(repo: Path, sha: str, files: list[str], since: datetime) -> list[Commit]:
    """Commits up to `sha` that touched any of `files`, made after `since`. Newest first."""
    check_sha(sha)
    if not files:
        return []
    out = await run_git(
        repo,
        "log",
        sha,
        f"--since={since.isoformat()}",
        "--name-only",
        f"--format={LOG_FORMAT}",
        "--",  # everything after this is a file name, even one that starts with "-"
        *files,
    )
    return parse_log(out)


async def deploy_tags(repo: Path, pattern: str = "v*", n: int = 3) -> list[str]:
    """The `n` newest tags that match `pattern`, newest first."""
    out = await run_git(repo, "tag", "--list", pattern, "--sort=-creatordate")
    return [t for t in out.splitlines() if t][:n]


async def blame_line(repo: Path, sha: str, file: str, line: int) -> Commit | None:
    """The commit that last changed this line of this file, as it was at `sha`."""
    check_sha(sha)
    try:
        out = await run_git(repo, "blame", "-L", f"{line},{line}", "--porcelain", sha, "--", file)
    except GitError:  # no such file, or the line is past the end
        return None
    commit = parse_blame(out)
    return commit.model_copy(update={"files": [file]}) if commit else None


async def read_code(
    repo: Path, sha: str, file: str, line: int, radius: int = 40
) -> CodeSnippet | None:
    """The code around `line` of `file`, exactly as it was at `sha`."""
    check_sha(sha)
    try:
        text = await run_git(repo, "show", f"{sha}:{file}")
    except GitError:
        return None
    return cut_window(text, file, line, radius)


async def resolve_base_sha(repo: Path, release: str, pattern: str = "v*") -> str | None:
    """The full commit sha a release was built from: its tag, or the release itself if that
    is already a commit sha (the assistant reports the deployed commit). None if neither is
    in the repo. A repo that cannot be read at all raises GitError."""
    await run_git(repo, "rev-parse", "--git-dir")  # raises GitError for a broken repo
    candidates = [tag_for_release(release, pattern)]
    if SHA.fullmatch(release):
        candidates.append(release)
    for ref in candidates:
        if ref is None:
            continue
        try:
            out = await run_git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        except GitError:
            continue  # not in this repo: try the next idea
        if FULL_SHA.fullmatch(out.strip()):
            return out.strip()
    return None


@dataclass(frozen=True)
class GitHistory:
    """The real History for the builder: the four wrappers above, bound to one repo."""

    repo: Path
    tag_pattern: str = "v*"
    tag_count: int = 3

    async def commits(self, sha: str, files: list[str], since: datetime) -> list[Commit]:
        return await recent_commits(self.repo, sha, files, since)

    async def blame(self, sha: str, file: str, line: int) -> Commit | None:
        return await blame_line(self.repo, sha, file, line)

    async def code(self, sha: str, file: str, line: int, radius: int) -> CodeSnippet | None:
        return await read_code(self.repo, sha, file, line, radius)

    async def tags(self) -> list[str]:
        return await deploy_tags(self.repo, self.tag_pattern, self.tag_count)
