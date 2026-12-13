"""Step 7.10: the fix and validate nodes, with a scripted fixer instead of Docker."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.core.config import load_config
from adlc.core.enums import ArtifactKind
from adlc.fakes import FakeTracker, MemoryRecorder
from adlc.fix.types import AgentRun, Checks, FixJob
from adlc.graph.build import build_graph
from adlc.graph.state import Deps
from tests.gitrepo import commit, git
from tests.unit.test_diff_guard import change
from tests.unit.test_gitleaks import FAKE, installed

TICKET = {"key": "BUG-1", "summary": "SECRET TICKET WORDS", "status": "ready-for-agent"}
THREAD: Any = {"configurable": {"thread_id": "BUG-1"}}
GOOD = change("app/lookup.py", "x = 1") + change("tests/test_lookup.py", "def test_x(): ...")
OK = Checks(tests_passed=True, lint_passed=True)
RED = Checks(tests_passed=False, lint_passed=True, test_output="1 failed: KeyError")


@dataclass
class ScriptedFixer:
    runs: list[AgentRun]
    checks: list[Checks] = field(default_factory=list)
    jobs: list[FixJob] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)

    def attempt(self, job: FixJob) -> AgentRun:
        self.jobs.append(job)
        return self.runs[len(self.jobs) - 1]

    def check(
        self, repo: Path, sha: str, patch: str, files_to_change: Sequence[str], setup: object = None
    ) -> Checks:
        self.checked.append(patch)
        return self.checks[len(self.checked) - 1]


def run_of(patch: str = GOOD, usd: str = "0.10", stopped: Any = "done") -> AgentRun:
    return AgentRun(patch, stopped, Decimal(usd), note="all done", steps=["Read app/lookup.py"])


async def go(tmp_path: Path, fixer: ScriptedFixer) -> tuple[dict[str, Any], Deps, Any]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "start", "2026-12-01T10:00:00+00:00", {"app/lookup.py": "x = 0\n"})
    config = load_config()
    service = config.services["mobile-app"].model_copy(
        update={
            "repo_path": repo,
            "toolchain": None,
            "target_branch": "main",
            "accept_reports": False,
        }
    )
    config = config.model_copy(update={"services": config.services | {"mobile-app": service}})
    deps = Deps(config=config, llms={}, tracker=FakeTracker(), fixer=fixer)  # type: ignore[arg-type]
    saver = InMemorySaver()
    app = build_graph(deps, saver)
    deps.saver_for_test = saver  # type: ignore[attr-defined]
    await app.ainvoke({"ticket": TICKET}, THREAD)
    state = await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), THREAD)
    return state, deps, app.get_state(THREAD).next


def saved(deps: Deps, kind: ArtifactKind) -> list[dict[str, Any]]:
    assert isinstance(deps.recorder, MemoryRecorder)
    return [data for _, k, data in deps.recorder.saved.values() if k is kind]


async def test_a_good_first_try_goes_to_the_pr(tmp_path: Path) -> None:
    fixer = ScriptedFixer([run_of()], [OK])
    state, deps, waiting = await go(tmp_path, fixer)
    assert waiting == ("gate_merge",)
    assert state["patch"] == GOOD and state["spent"]["fix"] == "0.10"
    assert state["attempts"][0]["files_changed"] == ["app/lookup.py", "tests/test_lookup.py"]
    assert saved(deps, ArtifactKind.diff)[0]["diff"] == GOOD
    assert saved(deps, ArtifactKind.transcript)[0]["steps"] == ["Read app/lookup.py"]
    assert len(fixer.jobs[0].sha) == 40 and fixer.jobs[0].cap_usd == Decimal("1.40")


async def test_a_failed_try_is_retried_with_facts_only(tmp_path: Path) -> None:
    fixer = ScriptedFixer([run_of(usd="0.50"), run_of()], [RED, OK])
    state, _, waiting = await go(tmp_path, fixer)
    assert waiting == ("gate_merge",) and len(state["attempts"]) == 2
    first, second = fixer.jobs
    assert "did not pass" not in first.prompt
    assert "Attempt 1 did not pass" in second.prompt and "KeyError" in second.prompt
    assert "all done" not in second.prompt
    assert "SECRET TICKET WORDS" not in first.prompt + first.system + second.prompt
    assert second.cap_usd == Decimal("0.90")


async def test_three_failures_end_the_run(tmp_path: Path) -> None:
    fixer = ScriptedFixer([run_of()] * 3, [RED] * 3)
    state, deps, _ = await go(tmp_path, fixer)
    assert state["outcome"] == "could_not_fix" and len(fixer.jobs) == 3
    assert state["patch"] == ""
    assert isinstance(deps.tracker, FakeTracker)
    assert "the tests failed" in deps.tracker.comments[-1][1]


async def test_a_patch_that_breaks_a_rule_is_never_run(tmp_path: Path) -> None:
    bad = change(".github/workflows/ci.yml", "x")
    fixer = ScriptedFixer([run_of(bad), run_of()], [OK])
    state, _, _ = await go(tmp_path, fixer)
    assert fixer.checked == [GOOD]
    assert "blocked path" in state["attempts"][0]["violations"][0]


async def test_a_patch_with_a_secret_is_not_stored(tmp_path: Path) -> None:
    key = "AKIAIOSFODNN7EXAMPLE"
    fixer = ScriptedFixer([run_of(change("app/lookup.py", f"K = '{key}'"))] * 3)
    state, deps, _ = await go(tmp_path, fixer)
    assert state["outcome"] == "could_not_fix"
    assert "diff" not in saved(deps, ArtifactKind.diff)[0]
    assert key not in str(deps.recorder) and key not in str(state)
    assert "possible secret (AWS access key)" in state["attempts"][0]["violations"][0]
    assert state["attempts"][0]["files_changed"] == ["app/lookup.py"]
    saver = deps.saver_for_test  # type: ignore[attr-defined]
    assert key not in str([(c.checkpoint, c.pending_writes) for c in saver.list(THREAD)])


async def test_out_of_money_stops_without_another_try(tmp_path: Path) -> None:
    fixer = ScriptedFixer([run_of(usd="1.40")], [RED])
    state, _, _ = await go(tmp_path, fixer)
    assert state["outcome"] == "budget" and len(fixer.jobs) == 1


async def test_the_gateway_refusing_for_money_also_stops(tmp_path: Path) -> None:
    fixer = ScriptedFixer([run_of(usd="0.10", stopped="budget")], [RED])
    state, _, _ = await go(tmp_path, fixer)
    assert state["outcome"] == "budget" and len(fixer.jobs) == 1


@installed
async def test_a_key_only_gitleaks_knows_fails_the_attempt(tmp_path: Path) -> None:
    fixer = ScriptedFixer([run_of(change("app/lookup.py", f'K = "{FAKE}"')), run_of()], [OK])
    state, deps, _ = await go(tmp_path, fixer)
    assert "gitleaks" in state["attempts"][0]["violations"][0]
    assert fixer.checked == [GOOD]  # the leaking patch was never run
    saver = deps.saver_for_test  # type: ignore[attr-defined]
    assert FAKE not in str([(c.checkpoint, c.pending_writes) for c in saver.list(THREAD)])
    assert FAKE not in str(deps.recorder)
