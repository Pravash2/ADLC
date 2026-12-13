"""The free end-to-end demo: a real git repo, real Postgres, real Docker tests, recorded model.

    uv run python scripts/demo.py setup          build (or rebuild) the demo world
    uv run python scripts/demo.py api            the dashboard's API on port 8765
    uv run python scripts/demo.py serve          or the runner, if you prefer the terminal
    uv run python scripts/demo.py approve SCRUM-201 --by you     any adlc command works

Everything lives in v2/.demo/ and in a database called adlc_demo. No key, no network, no cost.
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import NullPool, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from adlc.core.config import DEFAULT_PATH, load_config
from adlc.core.settings import load_settings

V2 = Path(__file__).resolve().parents[1]
DEMO = V2 / ".demo"
DATABASE = "adlc_demo"
SERVICE = "trinet-assistant"
RECORDED = "recorded"  # the model set of mock answers, added to the demo config

BUGGY = '''"""Answers for known questions."""

ANSWERS = {"q-1": "Yes, within 30 days.", "q-2": "Ask your HR partner."}


def lookup(question_id: str) -> str:
    return ANSWERS[question_id]
'''
FIXED_LINE = '    return ANSWERS.get(question_id, "")'
API = """from app.answers import lookup


def handle(question_id: str) -> dict[str, str]:
    return {"answer": lookup(question_id)}
"""
TEST = """from app.answers import lookup


def test_an_unknown_question_gets_an_empty_answer() -> None:
    assert lookup("q-42") == ""
"""


def database_url() -> URL:
    return make_url(load_settings().database_url.get_secret_value()).set(database=DATABASE)


def environment() -> dict[str, str]:
    return os.environ | {
        "DATABASE_URL": database_url().render_as_string(hide_password=False),
        "ADLC_CONFIG": str(DEMO / "adlc.yaml"),
        "ADLC_SCENARIO": str(DEMO / "scenario"),
        "ADLC_TICKETS": str(DEMO / "tickets.json"),
        "ADLC_PRS": str(DEMO / "prs"),
        # recorded answers only. "" would be ignored (env_ignore_empty), so .env would win
        "ADLC_MODELS": RECORDED,
        "JIRA_URL": "",
        "JIRA_PAT": "",
        "JIRA_API_TOKEN": "",
        "JIRA_AUTH": "",
        "LANGFUSE_HOST": "",
        "ALERT_WEBHOOK_URL": "",
    }


def git(repo: Path, *args: str) -> None:
    env = os.environ | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Demo Dev",
        "GIT_AUTHOR_EMAIL": "demo@example.com",
        "GIT_COMMITTER_NAME": "Demo Dev",
        "GIT_COMMITTER_EMAIL": "demo@example.com",
        "GIT_AUTHOR_DATE": "2026-12-08T08:00:00+00:00",
        "GIT_COMMITTER_DATE": "2026-12-08T08:00:00+00:00",
    }
    subprocess.run(["git", "-C", str(repo), *args], check=True, env=env, capture_output=True)


def write(path: Path, content: str | dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content, indent=2))


def call(name: str, **arguments: Any) -> dict[str, Any]:
    return {"tool_calls": [{"name": name, "arguments": arguments}], "usage": USAGE}


USAGE = {"input": 2400, "output": 180}

RCA = {
    "summary": "lookup() reads ANSWERS[question_id] directly, so an unknown question id raises "
    "KeyError and the API answers 500.",
    "evidence": [
        {
            "claim": "The lookup indexes the table with no default",
            "file": "app/answers.py",
            "line": 7,
            "log_quote": "KeyError: 'q-42'",
        },
        {"claim": "handle() calls lookup without a guard", "file": "app/api.py", "line": 5},
    ],
    "ruled_out": ["The database: the answers are a table in the code."],
    "fix_plan": "Use ANSWERS.get(question_id, '') and add a test for an unknown id.",
    "files_to_change": ["app/answers.py"],
    "confidence": "high",
}


def scripts() -> dict[str, dict[str, Any]]:
    triage = {
        "bug_class": "code",
        "service": SERVICE,
        "can_handle": True,
        "reason": "A KeyError in the answer lookup after release 1.4.2.",
    }
    fix = [
        call("read_file", path="app/answers.py"),
        call("write_file", path="tests/test_answers.py", content=TEST),
        call(
            "edit_file",
            path="app/answers.py",
            old="    return ANSWERS[question_id]",
            new=FIXED_LINE,
        ),
        call("run_tests", files=["app/answers.py"]),
        {"text": "Used .get with an empty default and added a test.", "usage": USAGE},
    ]
    return {
        "triage": {"responses": [{"json": triage, "usage": {"input": 900, "output": 60}}]},
        "rca": {
            "responses": [
                call("read_file", path="app/answers.py"),
                {"text": json.dumps(RCA), "usage": USAGE},
            ]
        },
        "fix": {"responses": fix},
    }


def build_files() -> None:
    shutil.rmtree(DEMO, ignore_errors=True)
    repo = DEMO / "repo"
    write(repo / "app/__init__.py", "")
    write(repo / "app/answers.py", BUGGY)
    write(repo / "app/api.py", API)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "release 1.4.2")
    git(repo, "tag", "v1.4.2")

    scenario = DEMO / "scenario"
    event = {
        "error_id": "DEMO-1",
        "title": "KeyError: 'q-42'",
        "first_seen": "2026-12-08T09:58:00+00:00",
        "release": "1.4.2",
        "platform": "python",
        "frames": [
            {"file": "app/api.py", "line": 5, "function": "handle"},
            {"file": "app/answers.py", "line": 7, "function": "lookup"},
        ],
    }
    write(scenario / "events.json", {"events": [event]})
    log = {
        "ts": "2026-12-08T09:58:01+00:00",
        "level": "ERROR",
        "message": "KeyError: 'q-42' for user priya.sharma@example.com",
    }
    write(scenario / "logs.json", {"logs": [log]})
    for name, script in scripts().items():
        write(scenario / "llm" / f"{name}.json", script)

    ready = {"labels": ["ready-for-agent"], "status": "ready-for-agent"}
    tickets = [
        {
            "key": "SCRUM-201",
            "summary": "Assistant returns 500 for some questions after release 1.4.2",
            "description": "Users get a 500. Error ID: DEMO-1. Reported by "
            "priya.sharma@example.com, +91 98765 43210.",
            "error_id": "DEMO-1",
            **ready,
        },
        {
            "key": "SCRUM-202",
            "summary": "Something is wrong with answers",
            "description": "No error id and no logs: the harness should hand this back.",
            **ready,
        },
    ]
    from adlc.adapters.tracker.file import FileTracker
    from adlc.core.models import Ticket

    FileTracker(DEMO / "tickets.json", "ready-for-agent", "ready-for-agent").seed(
        [Ticket.model_validate(t) for t in tickets]
    )

    case = {
        "id": "answers-keyerror",
        "service": SERVICE,
        "base_sha": "v1.4.2",
        "ticket": {"key": "SCRUM-1", "summary": tickets[0]["summary"], "status": "Ready"},
        "event": event,
        "logs": [log],
        "expected_files": ["app/answers.py"],
        "expected_cause": "The lookup has no default for an unknown id.",
    }
    write(DEMO / "evals/cases/answers-keyerror.json", case)

    config = yaml.safe_load(DEFAULT_PATH.read_text())
    config["use_models"] = ""
    config.setdefault("model_sets", {})[RECORDED] = config["models"]  # the mock answers
    config["pull_requests"] = "local"
    # the demo app is Python on `main`, whatever the real service entry says
    config["services"][SERVICE] |= {
        "repo_path": str(repo),
        "target_branch": "main",
        "toolchain": None,
        "accept_reports": False,
        "sandbox_image": None,
    }
    if not (V2 / ".tools/gitleaks").exists():
        config.pop("gitleaks", None)
    write(DEMO / "adlc.yaml", yaml.safe_dump(config, sort_keys=False))


async def fresh_database() -> None:
    url = database_url().set(database="postgres")
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    async with engine.connect() as conn:
        await conn.execute(text(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)"))
        await conn.execute(text(f"CREATE DATABASE {DATABASE}"))
    await engine.dispose()


def only_recorded() -> None:
    """Refuse to run if any stage would call a real model: the demo must cost nothing."""
    models = load_config(DEMO / "adlc.yaml").with_models(RECORDED).models
    real = {stage: m.provider for stage, m in models.items() if m.provider != "mock"}
    if real:
        raise SystemExit(f"demo stopped: these stages would call a real model: {real}")


def adlc(args: list[str]) -> int:
    only_recorded()
    return subprocess.run(["uv", "run", "adlc", *args], cwd=V2, env=environment()).returncode


def setup() -> int:
    build_files()
    asyncio.run(fresh_database())
    subprocess.run(
        ["uv", "run", "alembic", "upgrade", "head"], cwd=V2, env=environment(), check=True
    )
    adlc(["memory", "seed"])
    print("demo ready. Next: uv run python scripts/demo.py api")
    return 0


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        raise SystemExit(2)
    if args == ["setup"]:
        raise SystemExit(setup())
    if not (DEMO / "adlc.yaml").exists():
        raise SystemExit("run `uv run python scripts/demo.py setup` first")
    with_default = ["serve", "--interval", "5"] if args == ["serve"] else args
    if args == ["eval"]:  # the demo's own case, never mixed with the real reports
        with_default = ["eval", "--cases", str(DEMO / "evals/cases"), "--out", str(DEMO / "evals")]
    try:
        raise SystemExit(adlc(with_default))
    except KeyboardInterrupt:
        raise SystemExit(0) from None


if __name__ == "__main__":
    main()
