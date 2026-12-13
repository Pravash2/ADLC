"""A small complete world for end-to-end graph tests: a real temp git repo, recorded crash
and logs, a mock triage model, and a fixed clock."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from adlc.adapters.errors.fixture import FixtureErrorSource
from adlc.adapters.logs.fixture import FixtureLogSource
from adlc.adapters.tracker.file import scenario_tickets
from adlc.core.config import load_config
from adlc.fakes import FakeTracker
from adlc.graph.state import Deps
from adlc.llm.mock import MockLLM
from adlc.ports import ErrorSource, LogSource, Recorder
from tests.gitrepo import git, make_repo

SCENARIO = Path(__file__).resolve().parents[1] / "fixtures/scenarios/coverage-keyerror"
NOW = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


def ticket(**changes: Any) -> dict[str, Any]:
    base = scenario_tickets(SCENARIO / "scenario.json")[0].model_dump()
    return base | changes


def make_deps(
    tmp_path: Path,
    recorder: Recorder,
    tracker: FakeTracker | None = None,
    errors: ErrorSource | None = None,
    error_logs: LogSource | None = None,
) -> Deps:
    repo, sha = make_repo(tmp_path)
    git(repo, "tag", "v1.4.2", sha["c4"])  # release 1.4.2 was built from commit c4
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
    return Deps(
        config=config,
        llms={"triage": MockLLM.from_dir(SCENARIO / "llm", "claude-haiku-5-5")},
        tracker=tracker or FakeTracker(),  # type: ignore[arg-type]
        errors=errors or FixtureErrorSource(SCENARIO),
        error_logs=error_logs or FixtureLogSource(SCENARIO),
        recorder=recorder,
        clock=lambda: NOW,
    )
