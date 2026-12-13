import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from adlc.adapters.errors.fixture import FixtureErrorSource
from adlc.adapters.logs.fixture import FixtureLogSource
from adlc.adapters.tracker.file import scenario_tickets
from adlc.core.config import load_config
from adlc.fakes import FakeTracker
from adlc.graph.build import build_graph
from adlc.graph.state import EXITS, Deps
from adlc.llm.mock import MockLLM
from tests.gitrepo import git, make_repo

SCENARIO = Path(__file__).resolve().parents[2] / "fixtures/scenarios/coverage-keyerror"
THREAD: Any = {"configurable": {"thread_id": "T-1"}}
NOW = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
EMAIL = "priya.sharma@" + "example.com"


def ticket(**changes: Any) -> dict[str, Any]:
    base = scenario_tickets(SCENARIO / "scenario.json")[0].model_dump()
    return base | changes


async def run(
    tmp_path: Path, tkt: dict[str, Any] | None = None, repo_path: Path | None = None
) -> tuple[dict[str, Any], Deps, FakeTracker, dict[str, str]]:
    repo, sha = make_repo(tmp_path)
    git(repo, "tag", "v1.4.2", sha["c4"])  # release 1.4.2 was built from commit c4
    config = load_config()
    service = config.services["mobile-app"].model_copy(
        update={
            "repo_path": repo_path or repo,
            "toolchain": None,
            "target_branch": "main",
            "accept_reports": False,
        }
    )
    config = config.model_copy(update={"services": config.services | {"mobile-app": service}})
    tracker = FakeTracker()
    deps = Deps(
        config=config,
        llms={"triage": MockLLM.from_dir(SCENARIO / "llm", "claude-haiku-5-5")},
        tracker=tracker,  # type: ignore[arg-type]
        errors=FixtureErrorSource(SCENARIO),
        error_logs=FixtureLogSource(SCENARIO),
        clock=lambda: NOW,
    )
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": tkt or ticket()}, THREAD)
    return dict(app.get_state(THREAD).values), deps, tracker, sha


def exit_comments(tracker: FakeTracker) -> list[str]:
    return [b for _, b in tracker.comments if b.startswith("ADLC stopped here")]


# --- the pack is built and saved ---------------------------------------------------------------


async def test_the_pack_is_pinned_to_the_release_commit_and_saved(tmp_path: Path) -> None:
    state, deps, _, sha = await run(tmp_path)
    pack = await deps.recorder.load(state["evidence_ref"])
    assert pack["base_sha"] == sha["c4"]  # tag v1.4.2, not the newest commit c5
    assert deps.log[:4] == ["claim", "triage", "evidence", "root_cause"]


async def test_only_our_own_frames_and_the_commits_up_to_the_release(tmp_path: Path) -> None:
    state, deps, _, sha = await run(tmp_path)
    pack = await deps.recorder.load(state["evidence_ref"])
    assert [f["file"] for f in pack["event"]["frames"]] == ["src/answer.ts", "src/other.ts"]
    # last 14 days of the two files, up to the release (c5 is later); then the commit that
    # blame names for src/other.ts line 1 (c2, 20 Nov: older than 14 days, but it is the cause)
    assert [c["sha"] for c in pack["commits"]] == [sha["c4"], sha["c3"], sha["c2"]]
    assert any("line 5 fixed" in s["text"] for s in pack["snippets"])
    assert "two" not in "".join(s["text"] for s in pack["snippets"])  # the c5 change


async def test_logs_are_windowed_deduped_and_redacted(tmp_path: Path) -> None:
    state, deps, _, _ = await run(tmp_path)
    pack = await deps.recorder.load(state["evidence_ref"])
    messages = [x["message"] for x in pack["logs"]]
    assert not any("unrelated failure" in m for m in messages)  # hours before the error
    assert [x["count"] for x in pack["logs"] if x["level"] == "WARN"] == [2]
    assert "example.com" not in str(pack)
    assert "priya" not in str(pack)
    assert any("[REDACTED_EMAIL]" in m for m in messages)


async def test_the_state_keeps_only_the_id_of_the_pack_so_it_stays_small(tmp_path: Path) -> None:
    state, deps, _, _ = await run(tmp_path)
    assert "evidence" not in state
    assert state["evidence_ref"] in deps.recorder.saved  # type: ignore[attr-defined]
    assert len(json.dumps(state, default=str)) < 3_000


# --- when there is nothing to go on --------------------------------------------------------------


async def test_a_ticket_with_no_error_id_asks_for_one(tmp_path: Path) -> None:
    state, deps, tracker, _ = await run(tmp_path, ticket(error_id=None))
    assert state["outcome"] == "needs_info"
    assert "root_cause" not in deps.log
    assert exit_comments(tracker) == [f"ADLC stopped here. {EXITS['needs_info']}"]


async def test_an_error_id_nobody_knows_asks_for_more(tmp_path: Path) -> None:
    state, _, _, _ = await run(tmp_path, ticket(error_id="NOPE-1"))
    assert state["outcome"] == "needs_info"


async def test_a_release_we_cannot_find_says_which_one(tmp_path: Path) -> None:
    state, _, tracker, _ = await run(tmp_path, ticket(error_id="DEMO-2"))
    assert state["outcome"] == "needs_info"
    assert "Cannot find release '9.9.9'" in exit_comments(tracker)[0]


async def test_only_library_frames_and_no_logs_in_the_window_is_empty_so_it_asks(
    tmp_path: Path,
) -> None:
    # DEMO-3: only a node_modules frame, and it was first seen a day before every log line
    state, deps, tracker, _ = await run(tmp_path, ticket(error_id="DEMO-3"))
    assert state["outcome"] == "needs_info"
    assert "root_cause" not in deps.log
    assert exit_comments(tracker) == [f"ADLC stopped here. {EXITS['needs_info']}"]


async def test_a_repo_that_cannot_be_read_is_handed_back_with_its_own_reason(
    tmp_path: Path,
) -> None:
    state, deps, tracker, _ = await run(tmp_path, repo_path=tmp_path / "no-such-repo")
    assert state["outcome"] == "evidence_failed"
    assert "root_cause" not in deps.log
    assert exit_comments(tracker) == [f"ADLC stopped here. {EXITS['evidence_failed']}"]


async def test_a_repo_path_written_with_a_tilde_is_expanded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))  # the test repo is tmp_path/repo
    state, deps, _, sha = await run(tmp_path, repo_path=Path("~/repo"))
    assert (await deps.recorder.load(state["evidence_ref"]))["base_sha"] == sha["c4"]


# --- the old stub, and the exit detail -------------------------------------------------


async def test_without_sources_the_evidence_node_is_still_a_stub() -> None:
    config = load_config()
    deps = Deps(config=config, llms={}, tracker=FakeTracker())  # type: ignore[arg-type]
    app = build_graph(deps, InMemorySaver())
    await app.ainvoke({"ticket": ticket()}, THREAD)
    assert app.get_state(THREAD).values["evidence_ref"] == "stub-evidence"


@pytest.mark.parametrize("detail", [f"see {EMAIL} about it", "x" * 500])
async def test_an_exit_detail_is_redacted_and_cut(detail: str) -> None:
    deps = Deps(config=load_config(), llms={}, tracker=FakeTracker())  # type: ignore[arg-type]
    app = build_graph(deps, InMemorySaver())
    tracker: FakeTracker = deps.tracker  # type: ignore[assignment]
    await app.ainvoke(
        {"ticket": ticket(), "exit_reason": "needs_info", "exit_detail": detail}, THREAD
    )
    [comment] = exit_comments(tracker)
    assert "example.com" not in comment
    assert len(comment) <= len("ADLC stopped here. ") + len(EXITS["needs_info"]) + 1 + 200
