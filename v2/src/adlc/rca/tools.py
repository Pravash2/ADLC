"""The read-only tools the RCA agent may call. They can look; they cannot change anything.

Every tool is bound to ONE repo and ONE commit (the release's `base_sha`), so the agent reads
the code that was running when the error happened, not whatever branch is checked out. The
model picks every argument, so each one is checked; a problem comes back as 'error: ...'
text. What a tool returns is outsider text (code, commit messages, logs): it is redacted and
wrapped in <untrusted> tags before the model sees it.
"""

from pathlib import Path
from typing import Any, ClassVar

from adlc.core.models import LogLine
from adlc.evidence.git import GitError, blame_line, check_sha, run_git
from adlc.llm.types import ToolSpec
from adlc.ports import LogSearch
from adlc.privacy.defang import defang
from adlc.privacy.redact import redact_text
from adlc.rca.safe import MAX_HITS, MAX_LINES, parse_grep, safe_path, window_lines

MAX_PATTERN = 200
MAX_FILE_BYTES = 1_000_000  # read_file refuses anything bigger
MAX_COMMITS = 20
MAX_LOG_LINES = 100
LOG_HOURS = 24


def text_arg(arguments: dict[str, Any], name: str, *, required: bool = True) -> str:
    value = arguments.get(name)
    if value is None and not required:
        return ""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def int_arg(arguments: dict[str, Any], name: str, default: int) -> int:
    value = arguments.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be a whole number")
    return value


def schema(properties: dict[str, dict[str, str]], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required}


class ReadTool:
    """Subclasses write `read`; `run` adds what every tool needs: problems become 'error: ...'
    text, and good output is redacted and wrapped as outsider text."""

    spec: ClassVar[ToolSpec]

    async def read(self, arguments: dict[str, Any]) -> str:
        raise NotImplementedError

    async def run(self, arguments: dict[str, Any]) -> str:
        try:
            text = await self.read(arguments)
        except (ValueError, GitError) as exc:
            return f"error: {exc}"  # the model's mistake or git's: tell it, do not crash
        return defang(redact_text(text))


class RepoTool(ReadTool):
    """A tool that reads one repo at one commit."""

    def __init__(self, repo: Path, sha: str) -> None:
        self.repo, self.sha = repo, check_sha(sha)


class SearchCode(RepoTool):
    spec = ToolSpec(
        name="search_code",
        description=(
            f"Search the code at the release commit. Shows up to {MAX_HITS} matching lines as "
            "path:line: text. By default the pattern is plain text; set regex=true for a regex."
        ),
        parameters=schema(
            {
                "pattern": {"type": "string", "description": "text or regex to find"},
                "path": {"type": "string", "description": "optional folder or file to search in"},
                "regex": {"type": "boolean", "description": "treat the pattern as a regex"},
            },
            ["pattern"],
        ),
    )

    async def read(self, arguments: dict[str, Any]) -> str:
        pattern = text_arg(arguments, "pattern")
        if len(pattern) > MAX_PATTERN:
            raise ValueError(f"pattern is longer than {MAX_PATTERN} characters")
        where = [safe_path(arguments["path"])] if arguments.get("path") else []
        mode = "-E" if arguments.get("regex") is True else "-F"
        out = await run_git(
            self.repo, "grep", "-n", "-I", mode, "-e", pattern, self.sha, "--", *where, ok=(0, 1)
        )
        hits, total = parse_grep(out, self.sha)
        if total == 0:
            return "no matches"
        if total > len(hits):
            hits.append(f"... {total - len(hits)} more matches cut; narrow the pattern or path")
        return "\n".join(hits)


class ReadFile(RepoTool):
    spec = ToolSpec(
        name="read_file",
        description=(
            f"Read a file at the release commit, numbered, up to {MAX_LINES} lines at a time. "
            "Use start to read further."
        ),
        parameters=schema(
            {
                "path": {"type": "string", "description": "file path relative to the repo root"},
                "start": {"type": "integer", "description": "first line to show (default 1)"},
                "limit": {"type": "integer", "description": f"lines to show (max {MAX_LINES})"},
            },
            ["path"],
        ),
    )

    async def read(self, arguments: dict[str, Any]) -> str:
        path = safe_path(text_arg(arguments, "path"))
        start = int_arg(arguments, "start", 1)
        limit = int_arg(arguments, "limit", MAX_LINES)
        spec = f"{self.sha}:{path}"
        kind = (await run_git(self.repo, "cat-file", "-t", spec)).strip()
        if kind != "blob":
            raise ValueError(f"{path} is not a file")
        size = int((await run_git(self.repo, "cat-file", "-s", spec)).strip())
        if size > MAX_FILE_BYTES:
            raise ValueError(f"{path} is too large ({size} bytes)")
        text = await run_git(self.repo, "show", spec)
        if "\x00" in text:
            raise ValueError(f"{path} is a binary file")
        return window_lines(text, start, limit)


class GitLog(RepoTool):
    spec = ToolSpec(
        name="git_log",
        description=f"The last {MAX_COMMITS} commits up to the release, optionally for one path.",
        parameters=schema(
            {"path": {"type": "string", "description": "optional file or folder"}}, []
        ),
    )

    async def read(self, arguments: dict[str, Any]) -> str:
        where = [safe_path(arguments["path"])] if arguments.get("path") else []
        out = await run_git(
            self.repo, "log", self.sha, f"-n{MAX_COMMITS}", "--format=%h %as %s", "--", *where
        )
        return out.strip() or "no commits"


class GitBlame(RepoTool):
    spec = ToolSpec(
        name="git_blame",
        description="Which commit last changed one line of a file, as of the release.",
        parameters=schema(
            {
                "path": {"type": "string", "description": "file path"},
                "line": {"type": "integer", "description": "line number, from 1"},
            },
            ["path", "line"],
        ),
    )

    async def read(self, arguments: dict[str, Any]) -> str:
        path = safe_path(text_arg(arguments, "path"))
        line = int_arg(arguments, "line", 0)
        if line < 1:
            raise ValueError("line must be 1 or more")
        commit = await blame_line(self.repo, self.sha, path, line)
        if commit is None:
            return f"no such line: {path}:{line}"
        when = commit.date[:10]
        return f"{path}:{line} last changed in {commit.sha[:7]} on {when}: {commit.message}"


class QueryLogs(ReadTool):
    spec = ToolSpec(
        name="query_logs",
        description=(
            f"Find log lines containing a phrase, within {LOG_HOURS} hours of the error. "
            f"Shows up to {MAX_LOG_LINES} lines."
        ),
        parameters=schema(
            {"query": {"type": "string", "description": "phrase to find"}}, ["query"]
        ),
    )

    def __init__(self, logs: LogSearch, around: str) -> None:
        self.logs, self.around = logs, around

    async def read(self, arguments: dict[str, Any]) -> str:
        query = text_arg(arguments, "query")
        if len(query) > MAX_PATTERN:
            raise ValueError(f"query is longer than {MAX_PATTERN} characters")
        found: list[LogLine] = await self.logs.search(query, self.around, LOG_HOURS)
        if not found:
            return "no matching log lines"
        shown = found[:MAX_LOG_LINES]
        lines = [
            f"{x.ts} {x.level} {x.message}" + (f" (x{x.count})" if x.count > 1 else "")
            for x in shown
        ]
        if len(found) > len(shown):
            lines.append(f"... {len(found) - len(shown)} more lines cut; narrow the query")
        return "\n".join(lines)


def rca_tools(repo: Path, sha: str, logs: LogSearch | None, around: str) -> list[ReadTool]:
    """The tool set for one RCA run. No log tool when no log source is configured."""
    tools: list[ReadTool] = [
        SearchCode(repo, sha),
        ReadFile(repo, sha),
        GitLog(repo, sha),
        GitBlame(repo, sha),
    ]
    if logs is not None:
        tools.append(QueryLogs(logs, around))
    return tools
