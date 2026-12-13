"""Symbol tools for the RCA agent, backed by Serena (an MCP server that wraps a language server).

Two read-only questions: where is this function/class defined (find_symbol), and who uses it
(find_references). Serena itself can also edit files and run shell commands. We never expose
those: `SerenaBackend.call` only forwards the two names in ALLOWED, and the model only ever
sees our two tool classes.

Serena reads files from disk, not from git. So for each run we make a temporary detached
`git worktree` at the release commit, point Serena at it, and remove it afterwards in a
`finally`: the symbols then match the code the other tools read.
"""

import asyncio
import shutil
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Protocol

from mcp import Client, StdioServerParameters

from adlc.evidence.git import GitError, check_sha, run_git
from adlc.llm.types import ToolSpec
from adlc.rca.safe import safe_path
from adlc.rca.symbol_format import format_references, format_symbols
from adlc.rca.tools import ReadTool, schema, text_arg

ALLOWED = frozenset({"find_symbol", "find_referencing_symbols"})
CALL_TIMEOUT = 60.0  # seconds for one Serena answer (the first one waits for the language server)
SERENA_COMMAND = [
    "uvx", "--from", "serena-agent", "serena", "start-mcp-server",
    "--context", "agent", "--agent-interface", "tools",
    "--mode", "planning", "--mode", "no-onboarding", "--mode", "no-memories",
    "--enable-web-dashboard", "false", "--open-web-dashboard", "false",
]  # fmt: skip


class SymbolError(ValueError):
    """Serena said no, or took too long. A ValueError, so the tool turns it into 'error: ...'."""


class SymbolBackend(Protocol):
    """Where symbol answers come from: Serena in production, a fake in fast tests."""

    async def call(self, tool: str, arguments: dict[str, Any]) -> str: ...


class SerenaBackend:
    def __init__(self, client: Client) -> None:
        self._client = client

    async def call(self, tool: str, arguments: dict[str, Any]) -> str:
        if tool not in ALLOWED:
            raise SymbolError(f"{tool} is not allowed")  # edit and shell tools stop here
        try:
            result = await asyncio.wait_for(self._client.call_tool(tool, arguments), CALL_TIMEOUT)
        except TimeoutError:
            raise SymbolError(f"{tool} took more than {CALL_TIMEOUT:.0f}s") from None
        if result.is_error:
            raise SymbolError(f"{tool} failed: {result.content}")
        if result.structured_content and "result" in result.structured_content:
            return str(result.structured_content["result"])
        return "".join(getattr(part, "text", "") for part in result.content)


@asynccontextmanager
async def serena_backend(
    repo: Path, sha: str, command: list[str] | None = None
) -> AsyncIterator[SerenaBackend]:
    """Serena on a throwaway checkout of `sha`. Leaving the block stops Serena first, then
    removes the checkout, even if the block raised."""
    check_sha(sha)
    base = Path(tempfile.mkdtemp(prefix="adlc-rca-"))
    worktree = base / "src"
    await run_git(repo, "worktree", "add", "--detach", str(worktree), sha)
    try:
        args = [*(command or SERENA_COMMAND), "--project", str(worktree)]
        params = StdioServerParameters(command=args[0], args=args[1:])
        async with Client(params) as client:  # starts the process; its exit stops it
            yield SerenaBackend(client)
    except BaseExceptionGroup as group:
        # The client runs in task groups (nested), which wrap an error from our block in
        # groups of one. The caller should see its own error, not the wrappers.
        inner: BaseException = group
        while isinstance(inner, BaseExceptionGroup) and len(inner.exceptions) == 1:
            inner = inner.exceptions[0]
        if inner is group:
            raise
        raise inner from None
    finally:
        try:
            await run_git(repo, "worktree", "remove", "--force", str(worktree))
        except GitError:
            await run_git(repo, "worktree", "prune")
        shutil.rmtree(base, ignore_errors=True)


class FindSymbol(ReadTool):
    spec = ToolSpec(
        name="find_symbol",
        description=(
            "Find where a function, class or method is defined (language-aware, unlike a text "
            "search). Name paths look like 'check_coverage' or 'MyClass/my_method'. Shows up "
            "to 20 results as path:lines kind name."
        ),
        parameters=schema(
            {
                "name": {"type": "string", "description": "symbol name or name path"},
                "path": {"type": "string", "description": "optional file or folder to look in"},
                "substring": {"type": "boolean", "description": "match part of the name"},
            },
            ["name"],
        ),
    )

    def __init__(self, backend: SymbolBackend) -> None:
        self.backend = backend

    async def read(self, arguments: dict[str, Any]) -> str:
        wanted: dict[str, Any] = {"name_path_pattern": text_arg(arguments, "name")}
        if arguments.get("path"):
            wanted["relative_path"] = safe_path(arguments["path"])
        if arguments.get("substring") is True:
            wanted["substring_matching"] = True
        return format_symbols(await self.backend.call("find_symbol", wanted))


class FindReferences(ReadTool):
    spec = ToolSpec(
        name="find_references",
        description=(
            "Find every place that uses a function, class or method: the file, line, the "
            "function it is used in, and the code. Needs the file where the symbol is defined. "
            "Shows up to 20 results."
        ),
        parameters=schema(
            {
                "name": {"type": "string", "description": "symbol name or name path"},
                "path": {"type": "string", "description": "file where it is defined"},
            },
            ["name", "path"],
        ),
    )

    def __init__(self, backend: SymbolBackend) -> None:
        self.backend = backend

    async def read(self, arguments: dict[str, Any]) -> str:
        wanted = {
            "name_path": text_arg(arguments, "name"),
            "relative_path": safe_path(text_arg(arguments, "path")),
        }
        return format_references(await self.backend.call("find_referencing_symbols", wanted))
