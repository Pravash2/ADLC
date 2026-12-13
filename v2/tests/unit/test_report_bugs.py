"""A bug a person saw: no crash, no release. The ticket's words and the newest code."""

from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from adlc.core.config import load_config
from adlc.fakes import FakeTracker
from adlc.graph.build import build_graph
from adlc.graph.state import Deps
from adlc.llm.mock import MockLLM
from tests.gitrepo import git, make_repo

SCENARIO = Path(__file__).resolve().parents[2] / "fixtures/scenarios/coverage-keyerror"
THREAD: Any = {"configurable": {"thread_id": "T-9"}}
EMAIL = "priya.sharma@" + "example.com"
TICKET = {
    "key": "SCRUM-99",
    "summary": "Offline message shows the server address",
    "description": f"Seen by {EMAIL}. Turn the network off.",
    "status": "ready-for-agent",
}


async def run(tmp_path: Path, accept: bool, llms: list[str]) -> tuple[dict[str, Any], Deps, str]:
    repo, _ = make_repo(tmp_path)
    git(repo, "branch", "-M", "main")
    head = git(repo, "rev-parse", "HEAD").strip()
    config = load_config()
    service = config.services["mobile-app"].model_copy(
        update={
            "repo_path": repo,
            "toolchain": None,
            "target_branch": "main",
            "accept_reports": accept,
        }
    )
    config = config.model_copy(update={"services": config.services | {"mobile-app": service}})
    models = {stage: MockLLM.from_dir(SCENARIO / "llm", "m") for stage in llms}
    deps = Deps(config=config, llms=dict(models), tracker=FakeTracker())  # no error source
    app = build_graph(deps, InMemorySaver())
    if "rca" in llms:  # stop before the investigation: this is about the evidence
        await app.ainvoke({"ticket": TICKET}, THREAD, interrupt_before=["root_cause"])
    else:
        await app.ainvoke({"ticket": TICKET}, THREAD)
    return dict(app.get_state(THREAD).values), deps, head


async def test_the_report_and_the_newest_commit_become_the_evidence(tmp_path: Path) -> None:
    state, deps, head = await run(tmp_path, accept=True, llms=["triage"])
    pack = await deps.recorder.load(state["evidence_ref"])
    assert pack["base_sha"] == head
    assert "Turn the network off" in pack["report"]
    assert EMAIL not in str(pack) and "[REDACTED_EMAIL]" in pack["report"]


async def test_a_real_model_is_never_given_pretend_evidence(tmp_path: Path) -> None:
    state, deps, _ = await run(tmp_path, accept=False, llms=["triage", "rca"])
    assert state["exit_reason"] == "needs_info"
    assert "root_cause" not in deps.log
