"""Step 6.5: after approval, has the code moved on since the release that crashed?"""

from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.core.models import EvidenceItem, RootCause
from adlc.evidence.git import GitError
from adlc.fakes import FakeTracker, MemoryRecorder
from adlc.graph.build import build_graph
from adlc.llm.mock import MockLLM
from adlc.rca.drift import (
    Verdict,
    changed_files,
    check_drift,
    drift_verdict,
    line_still_there,
    target_head,
)
from tests.gitrepo import commit, git, numbered
from tests.unit.test_rca_node import answer, final, item
from tests.world import make_deps, ticket

THREAD: Any = {"configurable": {"thread_id": "T-6.5"}}
WHEN = "2026-12-09T10:00:00+00:00"
ANSWER = "src/answer.ts"


def claim(line: int, file: str = "a.ts") -> EvidenceItem:
    return EvidenceItem(claim="c", file=file, line=line)


# --- one line --------------------------------------------------------------------------------


def test_the_same_line_in_the_same_place() -> None:
    assert line_still_there(["a", "b", "c"], 2, ["a", "b", "c"])


def test_a_line_that_moved_is_still_there() -> None:
    assert line_still_there(["a", "b"], 2, ["new", "new", "a", "b"])


def test_a_changed_or_removed_line_is_not() -> None:
    assert not line_still_there(["x = table[id]"], 1, ["x = table.get(id)"])
    assert not line_still_there(["a", "b"], 2, ["a"])


def test_indentation_and_spacing_do_not_matter() -> None:
    assert line_still_there(["  return   x"], 1, ["\treturn x"])


def test_only_a_whole_line_counts() -> None:
    assert not line_still_there(["return x"], 1, ["return x + 1"])
    assert not line_still_there(["x"], 1, ["return x"])


@pytest.mark.parametrize("line", [0, -1, 3])
def test_a_line_outside_the_old_file_is_not_there(line: int) -> None:
    assert not line_still_there(["a", "b"], line, ["a", "b"])


def test_a_blank_line_tells_nothing_so_it_counts_as_there() -> None:
    assert line_still_there(["a", "   "], 2, ["a"])


# --- the whole RCA ---------------------------------------------------------------------------

OLD = {"a.ts": ["one", "two", "three", "four"]}


def verdict(lines: list[int], new: dict[str, list[str]]) -> Verdict:
    return drift_verdict([claim(n) for n in lines], OLD, new)


def test_nothing_gone() -> None:
    assert verdict([1, 2], OLD) == Verdict([], True)


def test_two_of_three_claims_left_still_holds() -> None:
    assert verdict([1, 2, 3], {"a.ts": ["one", "two"]}) == Verdict(["a.ts:3"], True)


def test_one_of_two_claims_left_does_not_hold() -> None:
    assert verdict([1, 2], {"a.ts": ["one", "TWO"]}) == Verdict(["a.ts:2"], False)


def test_an_rca_with_a_single_claim_needs_exactly_that_one() -> None:
    assert verdict([1], {"a.ts": ["one"]}).holds
    assert not verdict([1], {"a.ts": ["changed"]}).holds


def test_a_deleted_file_loses_its_claims() -> None:
    assert verdict([1, 2], {}) == Verdict(["a.ts:1", "a.ts:2"], False)


def test_a_file_unknown_at_the_release_loses_its_claims() -> None:
    result = drift_verdict([claim(1, "ghost.ts")], OLD, {"ghost.ts": ["one"]})
    assert result == Verdict(["ghost.ts:1"], False)


# --- with a real repository ------------------------------------------------------------------


def rca(lines: list[int], files: list[str] | None = None) -> RootCause:
    return RootCause(
        summary="lookup() reads the table without checking the id.",
        evidence=[claim(n, ANSWER) for n in lines],
        ruled_out=[],
        fix_plan="Return a default value.",
        files_to_change=files or [ANSWER],
        confidence="high",
    )


def make(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    base = commit(
        repo, "release", WHEN, {ANSWER: numbered(), "src/other.ts": "o\n", "README": "x\n"}
    )
    return repo, base


async def test_nothing_cited_changed_so_the_fix_goes_on_head(tmp_path: Path) -> None:
    repo, base = make(tmp_path)
    head = commit(repo, "docs", WHEN, {"README": "y\n"})
    result = await check_drift(repo, "main", base, rca([5, 8]))
    assert (result.head, result.changed, result.holds) == (head, [], True)


async def test_a_changed_file_with_the_cited_lines_intact_still_holds(tmp_path: Path) -> None:
    repo, base = make(tmp_path)
    commit(repo, "header", WHEN, {ANSWER: "// new header\n" + numbered()})
    result = await check_drift(repo, "main", base, rca([5, 8]))
    assert result.changed == [ANSWER] and result.gone == [] and result.holds


async def test_main_already_changed_the_line(tmp_path: Path) -> None:
    repo, base = make(tmp_path)
    commit(repo, "fixed", WHEN, {ANSWER: numbered({5: "line 5 but safe"})})
    result = await check_drift(repo, "main", base, rca([5, 8]))
    assert result.gone == [f"{ANSWER}:5"] and not result.holds


async def test_a_deleted_file_to_change_stops_even_if_the_claims_hold(tmp_path: Path) -> None:
    repo, base = make(tmp_path)
    git(repo, "rm", "-q", "src/other.ts")
    git(repo, "commit", "-qm", "drop other", when=WHEN)
    result = await check_drift(repo, "main", base, rca([5, 8], [ANSWER, "src/other.ts"]))
    assert result.gone == ["src/other.ts"] and not result.holds


async def test_a_file_the_fix_will_create_is_not_counted_as_lost(tmp_path: Path) -> None:
    repo, base = make(tmp_path)
    commit(repo, "header", WHEN, {ANSWER: "// h\n" + numbered()})
    result = await check_drift(repo, "main", base, rca([5, 8], [ANSWER, "src/new_test.ts"]))
    assert result.holds


async def test_the_remote_branch_wins_over_the_local_one(tmp_path: Path) -> None:
    repo, base = make(tmp_path)
    newer = commit(repo, "newer", WHEN, {"README": "y\n"})
    git(repo, "update-ref", "refs/remotes/origin/main", newer)
    git(repo, "reset", "-q", "--hard", base)
    assert await target_head(repo, "main") == newer


async def test_a_missing_branch_is_a_git_error(tmp_path: Path) -> None:
    repo, _ = make(tmp_path)
    with pytest.raises(GitError):
        await target_head(repo, "release-9")


async def test_a_file_name_is_never_read_as_a_git_pattern(tmp_path: Path) -> None:
    repo, base = make(tmp_path)
    head = commit(repo, "header", WHEN, {ANSWER: "// h\n" + numbered()})
    assert await changed_files(repo, base, head, [":(glob)**/*"]) == []
    assert await changed_files(repo, base, head, []) == []


# --- in the graph --------------------------------------------------------------------------------


async def approved_after(
    tmp_path: Path, change: dict[str, str] | None, items: list[dict[str, Any]] | None = None
) -> tuple[dict[str, Any], Any, FakeTracker]:
    """Run to Gate 1, let main move on (`change`), then approve."""
    tracker = FakeTracker()
    deps = make_deps(tmp_path, MemoryRecorder(), tracker)
    deps.llms["rca"] = MockLLM({"rca": [final(answer(items))]}, "claude-sonnet-5-5")
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, THREAD)
    repo = deps.config.services["mobile-app"].repo_path
    if change:
        commit(repo, "main moved on", WHEN, change)
    await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), THREAD)
    return dict(app.get_state(THREAD).values), (deps, app), tracker


def on_main(**changes: str) -> dict[str, str]:
    """src/answer.ts as it is at the head of the test repo, with some lines changed."""
    lines = {2: "two", 5: "line 5 fixed", 8: "line 8 reworked"}
    return {ANSWER: numbered(lines | {int(k[1:]): v for k, v in changes.items()})}


async def test_an_untouched_file_goes_on_to_the_fix(tmp_path: Path) -> None:
    state, (deps, app), _ = await approved_after(tmp_path, {"src/other.ts": "o3\n"})
    assert app.get_state(THREAD).next == ("gate_merge",)
    assert deps.log.index("drift_check") < deps.log.index("fix")
    head = git(deps.config.services["mobile-app"].repo_path, "rev-parse", "HEAD")
    assert state["fix_base"] == head


async def test_main_changed_the_line_so_the_run_exits_code_moved(tmp_path: Path) -> None:
    state, (deps, _), tracker = await approved_after(tmp_path, on_main(l5="line 5 is safe now"))
    assert state["outcome"] == "code_moved" and "fix" not in deps.log
    comment = next(b for _, b in tracker.comments if b.startswith("ADLC stopped here"))
    assert "may already be fixed" in comment and f"{ANSWER}:5" in comment


async def test_a_change_that_leaves_enough_evidence_is_noted_in_the_pr(tmp_path: Path) -> None:
    items = [item(), item(line=8), item(line=9)]
    state, _, _ = await approved_after(tmp_path, on_main(l9="line 9 changed"), items)
    assert ANSWER in state["drift_note"] and "still matches" in state["drift_note"]
    assert state["pr"]["note"] == state["drift_note"]


async def test_a_change_elsewhere_in_a_cited_file_is_noted_too(tmp_path: Path) -> None:
    # c5 in the test repo changed line 2 after the release; the cited lines 5 and 8 are intact
    state, _, _ = await approved_after(tmp_path, None)
    assert "since the release" in state["pr"]["note"]


async def test_a_missing_target_branch_hands_back(tmp_path: Path) -> None:
    deps = make_deps(tmp_path, MemoryRecorder())
    deps.llms["rca"] = MockLLM({"rca": [final(answer())]}, "claude-sonnet-5-5")
    service = deps.config.services["mobile-app"].model_copy(update={"target_branch": "gone"})
    services = deps.config.services | {"mobile-app": service}
    deps.config = deps.config.model_copy(update={"services": services})
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, THREAD)
    done = await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), THREAD)
    assert done["outcome"] == "evidence_failed"
