"""The eval runner on one case with a recorded model: scores, report, and the change."""

import json
from pathlib import Path

from adlc.core.config import load_config
from adlc.core.models import ErrorEvent, StackFrame, Ticket
from adlc.llm.base import LLM
from adlc.llm.mock import MockLLM
from adlc.ops.evals import Case, run_evals
from tests.gitrepo import git, make_repo

TRIAGE = {"bug_class": "code", "service": "mobile-app", "can_handle": True, "reason": "a crash"}


def answer(files: list[str]) -> str:
    return json.dumps(
        {
            "summary": "The lookup reads a key that is not there and crashes.",
            "evidence": [
                {"claim": "reads line 5", "file": "src/answer.ts", "line": 5},
                {"claim": "called here", "file": "src/other.ts", "line": 1},
            ],
            "ruled_out": [],
            "fix_plan": "Use a default value when the key is missing.",
            "files_to_change": files,
            "confidence": "high",
        }
    )


def models(files: list[str]) -> dict[str, LLM]:
    return {
        "triage": MockLLM({"triage": [{"json": TRIAGE}]}, "m"),
        "rca": MockLLM({"rca": [{"text": answer(files), "usage": {"input": 1000}}]}, "m"),
    }


async def test_scores_report_and_change(tmp_path: Path) -> None:
    repo, sha = make_repo(tmp_path)
    git(repo, "status")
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
    case = Case(
        id="c1",
        service="mobile-app",
        base_sha=sha["c4"],
        ticket=Ticket(key="SCRUM-1", summary="crash", status="Ready"),
        event=ErrorEvent(
            error_id="E1",
            title="boom",
            first_seen="2026-12-08T09:58:00+00:00",
            frames=[StackFrame(file="src/answer.ts", line=5, function="f")],
        ),
        expected_files=["src/answer.ts"],
        expected_cause="a missing key",
    )
    out = tmp_path / "out"

    [wrong] = await run_evals([case], config, lambda: models(["src/other.ts"]), out)
    assert not wrong.files_ok and wrong.cause_ok is None and wrong.steps == 1
    assert wrong.outcome == "rca_only" and wrong.usd > 0

    (out / "labels.yaml").write_text(f'c1:\n  "{wrong.answer}": true\n')
    [right] = await run_evals([case], config, lambda: models(["src/answer.ts"]), out)
    assert right.files_ok and right.cause_ok is True
    page = (out / "mobile-app.md").read_text()
    assert "Right files: 1 of 1 (change: +1)" in page and "Right cause: 1 of 1" in page
