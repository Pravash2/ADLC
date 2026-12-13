"""The real Serena on the demo repo. Slow and needs the network the first time, so it only runs
when you ask: ADLC_SERENA_TEST=1 uv run pytest tests/integration/test_serena_real.py"""

import os
import subprocess
from pathlib import Path

import pytest

from adlc.rca.symbols import FindReferences, FindSymbol, serena_backend
from tests.gitrepo import git

DEMO = Path(__file__).resolve().parents[3] / "v1/demo/repo_template"

pytestmark = pytest.mark.skipif(
    os.environ.get("ADLC_SERENA_TEST") != "1", reason="set ADLC_SERENA_TEST=1 to run"
)


def serena_processes(marker: str) -> list[str]:
    out = subprocess.run(["pgrep", "-fl", marker], capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if "pgrep" not in line]


async def test_real_serena_finds_the_symbol_and_its_callers_then_leaves_nothing_behind(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    subprocess.run(["cp", "-R", str(DEMO), str(repo)], check=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "release")
    sha = git(repo, "rev-parse", "HEAD")

    async with serena_backend(repo, sha) as backend:
        found = await FindSymbol(backend).run({"name": "check_coverage"})
        users = await FindReferences(backend).run(
            {"name": "check_coverage", "path": "legal_demo/coverage.py"}
        )
        checkout = git(repo, "worktree", "list").split("\n")[1].split()[0]
        unique = Path(checkout).parent.name  # adlc-rca-xxxx: macOS shows /var and /private/var
        assert serena_processes(unique)
    assert "legal_demo/coverage.py:11-13 Function check_coverage" in found
    assert "legal_demo/answer.py:8 (in answer): if not check_coverage(state, topic):" in users
    assert serena_processes(unique) == []
    assert not Path(checkout).exists()
    assert git(repo, "worktree", "list").count("\n") == 0
