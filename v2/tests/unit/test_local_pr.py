"""Step 8.1: the branch name, the two files, and the PR from a whole run."""

import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.adapters.prs.body import pr_body, pr_title
from adlc.adapters.prs.branch import branch_name
from adlc.adapters.prs.local import LocalPRs
from adlc.core.config import load_config
from adlc.core.models import Attempt, EvidenceItem, RootCause
from adlc.fakes import FakeTracker
from adlc.graph.build import build_graph
from adlc.graph.pr_node import words_for_branch
from adlc.graph.state import Deps
from adlc.ports import PRDraft
from tests.gitrepo import commit, git
from tests.unit.test_fix_node import OK, ScriptedFixer, run_of

PATCH = (
    "diff --git a/app/lookup.py b/app/lookup.py\n"
    "--- a/app/lookup.py\n+++ b/app/lookup.py\n"
    "@@ -1 +1 @@\n-x = COVERAGE[state]\n+x = COVERAGE.get(state, [])\n"
    "diff --git a/tests/test_lookup.py b/tests/test_lookup.py\n"
    "new file mode 100644\n--- /dev/null\n+++ b/tests/test_lookup.py\n"
    "@@ -0,0 +1 @@\n+def test_missing_state(): ...\n"
)


@pytest.mark.parametrize(
    ("summary", "expected"),
    [
        ("Answer API returns 500 for some users", "adlc/SCRUM-101-answer-api-returns-500"),
        ("KeyError: 'q-42' in lookup!", "adlc/SCRUM-101-keyerror-q-42-in-lookup"),
        ("", "adlc/SCRUM-101"),
        ("!!! ???", "adlc/SCRUM-101"),
        ("a" * 50 + " short", "adlc/SCRUM-101"),  # the first word does not fit: stop there
        ("one " + "b" * 50 + " two", "adlc/SCRUM-101-one"),
    ],
)
def test_branch_name(summary: str, expected: str) -> None:
    assert branch_name("SCRUM-101", summary) == expected


def test_the_name_never_passes_40_characters() -> None:
    name = branch_name("SCRUM-101", "ab " * 40)
    assert 37 <= len(name) <= 40 and name.endswith("-ab")
    # exactly 40 is allowed
    assert len(branch_name("SCRUM-101", "x" * 25)) == 40


@pytest.mark.parametrize("key", ["", "scrum-1", "SCRUM", "../etc-1", "SCRUM-1/x", "SCRUM-1\n"])
def test_a_strange_key_is_refused(key: str) -> None:
    with pytest.raises(ValueError):
        branch_name(key, "anything")


def test_personal_data_stays_out_of_the_branch() -> None:
    words = words_for_branch("crash for priya.sharma@example.com on login")
    assert "priya" not in words and "REDACTED" not in words and "login" in words


def draft(**changes: Any) -> PRDraft:
    base: dict[str, Any] = {
        "key": "SCRUM-101",
        "branch": "adlc/SCRUM-101-x",
        "title": "SCRUM-101: fix the lookup",
        "body": "why\n",
        "patch": PATCH,
    }
    return PRDraft(**(base | changes))


async def test_two_files_are_written_and_the_patch_is_exact(tmp_path: Path) -> None:
    folder = tmp_path / "deep" / "prs"
    pr = await LocalPRs(folder).open(draft())
    assert (folder / "SCRUM-101.patch").read_bytes() == PATCH.encode()
    text = (folder / "SCRUM-101.md").read_text()
    assert text.startswith("# SCRUM-101: fix the lookup\n")
    assert "adlc/SCRUM-101-x" in text and "\n\nwhy\n" in text
    assert pr.url == str(folder / "SCRUM-101.md") and pr.draft and pr.branch == "adlc/SCRUM-101-x"


async def test_windows_line_endings_survive_and_a_repeat_is_fine(tmp_path: Path) -> None:
    prs = LocalPRs(tmp_path)
    await prs.open(draft(patch="old\n"))
    await prs.open(draft(patch="+a\r\n"))
    assert (tmp_path / "SCRUM-101.patch").read_bytes() == b"+a\r\n"


def test_the_body_has_the_cause_the_proof_and_the_cost_without_personal_data() -> None:
    rca = RootCause(
        summary="A missing key crashes the lookup for priya.sharma@example.com.",
        evidence=[EvidenceItem(claim="no default", file="app/lookup.py", line=1)],
        ruled_out=[],
        fix_plan="Use get() with a default.",
        files_to_change=["app/lookup.py"],
        confidence="high",
    )
    attempt = Attempt(
        number=2,
        stopped="done",
        tests_passed=True,
        lint_passed=True,
        test_output="``` 1 passed",
        files_changed=["app/lookup.py"],
        lines_changed=4,
    )
    body = pr_body("BUG-1", rca, attempt, {"rca": "0.20", "fix": "0.35"}, ["sam"], "main moved")
    for part in ("app/lookup.py:1", "1 passed", "attempt 2", "total: $0.5500", "main moved", "sam"):
        assert part in body
    assert "priya" not in body + pr_title("BUG-1", rca)
    assert len(re.findall("```", body)) == 2  # the output cannot break out of its block
    assert len(pr_title("BUG-1", rca)) <= 72


async def test_a_whole_run_writes_a_patch_that_git_accepts(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "start", "2026-12-01T10:00:00+00:00", {"app/lookup.py": "x = COVERAGE[state]\n"})
    config = load_config().model_copy(update={"gitleaks": None})
    service = config.services["mobile-app"].model_copy(
        update={
            "repo_path": repo,
            "toolchain": None,
            "target_branch": "main",
            "accept_reports": False,
        }
    )
    config = config.model_copy(update={"services": config.services | {"mobile-app": service}})
    tracker = FakeTracker()
    deps = Deps(
        config=config,
        llms={},
        tracker=tracker,  # type: ignore[arg-type]
        fixer=ScriptedFixer([run_of(PATCH)], [OK]),
        prs=LocalPRs(tmp_path / "prs"),
    )
    app = build_graph(deps, InMemorySaver())
    thread: Any = {"configurable": {"thread_id": "SCRUM-101"}}
    ticket = {"key": "SCRUM-101", "summary": "Answer API crash", "status": "ready-for-agent"}
    await app.ainvoke({"ticket": ticket}, thread)
    state = await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), thread)

    patch = tmp_path / "prs" / "SCRUM-101.patch"
    assert "COVERAGE.get(state, [])" in patch.read_text()
    assert "tests/test_lookup.py" in patch.read_text()
    subprocess.run(["git", "-C", str(repo), "apply", "--check", str(patch)], check=True)
    assert state["pr"]["branch"] == "adlc/SCRUM-101-answer-api-crash"
    assert app.get_state(thread).next == ("gate_merge",)
    assert ("SCRUM-101", config.labels.pr_open) in tracker.labels
    assert str(tmp_path / "prs" / "SCRUM-101.md") in tracker.comments[-1][1]
