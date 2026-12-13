import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from adlc.rca.symbols import (
    ALLOWED,
    FindReferences,
    FindSymbol,
    SerenaBackend,
    SymbolError,
    serena_backend,
)
from tests.gitrepo import commit, git

FAKE = [sys.executable, str(Path(__file__).resolve().parents[1] / "fake_serena.py")]
SYMBOL = json.dumps(
    [
        {
            "name_path": "check_coverage",
            "kind": "Function",
            "relative_path": "legal_demo/coverage.py",
            "body_location": {"start_line": 10, "end_line": 12},
        }
    ]
)


class FakeBackend:
    def __init__(self, answer: str = SYMBOL, error: Exception | None = None) -> None:
        self.answer, self.error = answer, error
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, tool: str, arguments: dict[str, Any]) -> str:
        self.calls.append((tool, arguments))
        if self.error:
            raise self.error
        return self.answer


def body(output: str) -> str:
    assert output.startswith("<untrusted id=")
    return output.split(">", 1)[1].rsplit("</untrusted", 1)[0].strip("\n")


# --- the two tools ------------------------------------------------------------------------------


async def test_find_symbol_asks_serena_and_shows_the_short_form() -> None:
    backend = FakeBackend()
    out = await FindSymbol(backend).run({"name": "check_coverage"})
    assert body(out) == "legal_demo/coverage.py:11-13 Function check_coverage"
    assert backend.calls == [("find_symbol", {"name_path_pattern": "check_coverage"})]


async def test_find_symbol_passes_a_clean_path_and_the_substring_flag() -> None:
    backend = FakeBackend()
    await FindSymbol(backend).run({"name": "cov", "path": "./legal_demo//", "substring": True})
    assert backend.calls[0][1] == {
        "name_path_pattern": "cov",
        "relative_path": "legal_demo",
        "substring_matching": True,
    }


async def test_find_references_needs_a_path_and_sends_both() -> None:
    backend = FakeBackend(answer="{}")
    out = await FindReferences(backend).run({"name": "check_coverage", "path": "a/b.py"})
    assert body(out) == "no references found"
    assert backend.calls == [
        ("find_referencing_symbols", {"name_path": "check_coverage", "relative_path": "a/b.py"})
    ]
    assert (await FindReferences(backend).run({"name": "x"})).startswith("error: ")


async def test_find_references_cleans_the_path_and_refuses_one_that_leaves_the_repo() -> None:
    backend = FakeBackend(answer="{}")
    await FindReferences(backend).run({"name": "f", "path": "./a//b.py"})
    assert backend.calls[0][1]["relative_path"] == "a/b.py"
    out = await FindReferences(backend).run({"name": "f", "path": "../b.py"})
    assert out.startswith("error: ") and len(backend.calls) == 1


@pytest.mark.parametrize(
    "arguments",
    [{}, {"name": ""}, {"name": 3}, {"name": "x", "path": "../etc"}, {"name": "x", "path": "/abs"}],
)
async def test_bad_arguments_never_reach_serena(arguments: dict[str, Any]) -> None:
    backend = FakeBackend()
    assert (await FindSymbol(backend).run(arguments)).startswith("error: ")
    assert backend.calls == []


async def test_a_serena_failure_is_error_text_not_a_crash() -> None:
    backend = FakeBackend(error=SymbolError("find_symbol took more than 60s"))
    out = await FindSymbol(backend).run({"name": "x"})
    assert out == "error: find_symbol took more than 60s"


async def test_the_answer_is_redacted_and_wrapped_like_every_other_tool() -> None:
    email = "priya.sharma@" + "example.com"
    leaky = json.dumps(
        [
            {
                "name_path": f"f_{email}",
                "kind": "Function",
                "relative_path": "a.py",
                "body_location": {"start_line": 0, "end_line": 0},
            }
        ]
    )
    out = await FindSymbol(FakeBackend(answer=leaky)).run({"name": "f"})
    assert email not in out and "[REDACTED_EMAIL]" in out


# --- the allowlist --------------------------------------------------------------------------------


class RecordingClient:
    def __init__(self) -> None:
        self.called: list[str] = []

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.called.append(name)
        await asyncio.sleep(0)
        raise AssertionError("must not be reached")


def test_only_the_two_read_tools_are_allowed() -> None:
    assert {"find_symbol", "find_referencing_symbols"} == ALLOWED


@pytest.mark.parametrize(
    "name",
    ["replace_symbol_body", "execute_shell_command", "create_text_file", "rename_symbol", ""],
)
async def test_a_write_or_shell_tool_is_refused_before_it_reaches_serena(name: str) -> None:
    client = RecordingClient()
    with pytest.raises(SymbolError, match="not allowed"):
        await SerenaBackend(client).call(name, {})  # type: ignore[arg-type]
    assert client.called == []


# --- the session: a throwaway checkout of the release, then clean up ------------------------------


def make_repo(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    old = commit(repo, "release", "2026-12-01T10:00:00+00:00", {"marker.txt": "RELEASE\n"})
    new = commit(repo, "later", "2026-12-02T10:00:00+00:00", {"marker.txt": "NEWER\n"})
    return repo, old, new


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def test_serena_sees_the_release_commit_not_the_newest(tmp_path: Path) -> None:
    repo, old, _ = make_repo(tmp_path)
    async with serena_backend(repo, old, FAKE) as backend:
        out = await FindSymbol(backend).run({"name": "f"})
    assert "RELEASE" not in out  # the marker is not shown by our short form ...
    async with serena_backend(repo, old, FAKE) as backend:
        raw = await backend.call("find_symbol", {"name_path_pattern": "f"})
    assert json.loads(raw)[0]["marker"] == "RELEASE"  # ... but the fake read the old version
    assert (repo / "marker.txt").read_text().strip() == "NEWER"  # and our checkout is untouched


async def test_after_the_block_serena_is_stopped_and_the_checkout_is_gone(tmp_path: Path) -> None:
    repo, old, _ = make_repo(tmp_path)
    async with serena_backend(repo, old, FAKE) as backend:
        await backend.call("find_symbol", {"name_path_pattern": "f"})
        worktrees = git(repo, "worktree", "list").split("\n")
        assert len(worktrees) == 2
        checkout = Path(worktrees[1].split()[0])
        pid = int((checkout.parent / "pid").read_text())
        assert alive(pid) and checkout.is_dir()
    await asyncio.sleep(0.5)
    assert not alive(pid)
    assert not checkout.exists() and not checkout.parent.exists()
    assert git(repo, "worktree", "list").count("\n") == 0  # only the main checkout is left


async def test_cleanup_also_happens_when_the_block_raises(tmp_path: Path) -> None:
    repo, old, _ = make_repo(tmp_path)
    with pytest.raises(RuntimeError, match="boom"):
        async with serena_backend(repo, old, FAKE):
            raise RuntimeError("boom")
    assert git(repo, "worktree", "list").count("\n") == 0


async def test_a_write_tool_on_the_real_wire_is_refused_and_changes_nothing(tmp_path: Path) -> None:
    repo, old, _ = make_repo(tmp_path)
    async with serena_backend(repo, old, FAKE) as backend:
        with pytest.raises(SymbolError):
            await backend.call("replace_symbol_body", {"name_path": "f", "relative_path": "m.py"})
        raw = await backend.call("find_symbol", {"name_path_pattern": "f"})
    assert json.loads(raw)[0]["marker"] == "RELEASE"  # the fake's write tool never ran


@pytest.mark.parametrize("sha", ["main", "--output=x", "", "HEAD~1"])
async def test_a_revision_that_is_not_a_sha_is_refused_before_anything_starts(
    tmp_path: Path, sha: str
) -> None:
    repo, _, _ = make_repo(tmp_path)
    with pytest.raises(ValueError):
        async with serena_backend(repo, sha, FAKE):
            pass
    assert git(repo, "worktree", "list").count("\n") == 0
