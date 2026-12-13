"""The dashboard API (10.1): same JSON shapes as the contract the UI is tested against, and the
two gates driven through it."""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from adlc.adapters.tracker.file import FileTracker, scenario_tickets
from adlc.api.app import create_app
from adlc.core.settings import load_settings
from adlc.db.tables import WorkItem
from adlc.graph.poller import poll_once
from adlc.serve import make_intake
from adlc.wiring import Harness, open_harness
from tests import conftest

V2 = Path(__file__).parents[2]
SCENARIO = V2 / "fixtures/scenarios/coverage-keyerror/scenario.json"
CONTRACT = json.loads((V2 / "apps/admin/src/test/fixtures/live-contract.json").read_text())


@pytest.fixture
async def harness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, session: object
) -> AsyncIterator[Harness]:
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())
    for name in ("ADLC_SCENARIO", "ADLC_MODELS", "ADLC_CONFIG", "LANGFUSE_HOST", "JIRA_URL"):
        monkeypatch.setenv(name, "")
    tickets = tmp_path / "tickets.json"
    FileTracker(tickets, "ready-for-agent", "ready-for-agent").seed(scenario_tickets(SCENARIO))
    async with open_harness(conftest.test_database_url(), load_settings(), tickets) as opened:
        # the saved graphs are not our tables, so the session fixture does not empty them
        for key in ("SCRUM-101", "SCRUM-102", "SCRUM-103"):
            await opened.saver.adelete_thread(key)
        await poll_once(make_intake(opened))
        yield opened


def client(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")


def same_shape(ours: dict[str, Any], theirs: dict[str, Any]) -> None:
    assert set(ours) == set(theirs), set(ours) ^ set(theirs)


async def detail(http: httpx.AsyncClient) -> dict[str, Any]:
    items = (await http.get("/api/v1/work-items")).json()
    same_shape(items[0], CONTRACT["work_items"][0])
    return dict((await http.get(f"/api/v1/work-items/{items[0]['id']}")).json())


async def decide(http: httpx.AsyncClient, app: Any, body: dict[str, Any]) -> httpx.Response:
    response = await http.post("/api/v1/approvals", json=body)
    for task in list(app.state.background):
        await task
    return response


async def test_both_gates_through_the_api(harness: Harness) -> None:
    app = create_app(harness, "sam")
    async with client(app) as http:
        first = await detail(http)
        assert first["item"]["status"] == "waiting_approval" and first["item"]["stage"] == "plan"
        spec = (
            next(a for a in first["artifacts"] if a["kind"] == "spec")
            if first["artifacts"]
            else None
        )
        body = {"run_id": first["runs"][0]["id"], "gate": "spec", "decision": "approved"}
        answer = await decide(http, app, body)
        assert answer.status_code == 200, answer.text
        same_shape(answer.json(), CONTRACT["approval_response"])
        assert (await decide(http, app, body)).status_code == 409  # already answered

        second = await detail(http)
        assert second["item"]["stage"] == "test", second["item"]
        sample = CONTRACT["details"]["SCRUM-97"]
        for part in ("runs", "approvals", "events"):
            same_shape(second[part][0], sample[part][0])
        same_shape(second, sample)
        merge = body | {"gate": "merge"}
        assert (await decide(http, app, merge)).status_code == 200
        third = await detail(http)
        assert (third["item"]["stage"], third["item"]["status"]) == ("release", "done")
        assert [a["gate"] for a in third["approvals"]] == ["spec", "merge"]
    assert spec is None or spec["content_md"]


async def test_rejecting_needs_a_comment_and_closes_the_run(harness: Harness) -> None:
    app = create_app(harness, "sam")
    async with client(app) as http:
        run_id = (await detail(http))["runs"][0]["id"]
        body = {"run_id": run_id, "gate": "spec", "decision": "rejected"}
        assert (await decide(http, app, body)).status_code == 422
        assert (await decide(http, app, body | {"comment": "wrong file"})).status_code == 200
        assert (await detail(http))["item"]["status"] == "done"
        learned = (await http.get("/api/v1/learning")).json()
        assert learned["gates"] == [
            {"gate": "rca", "approved": 0, "rejected": 1, "changes_requested": 0}
        ]
        assert learned["reasons"][0]["comment"] == "wrong file" and learned["first_try_rate"] == 0
        assert learned["themes"][0]["code"] == "wrong_place"


async def test_only_this_machine_may_write(harness: Harness) -> None:
    async with client(create_app(harness)) as http:
        evil = await http.post("/api/v1/sync/jira", headers={"origin": "https://evil.example"})
        assert evil.status_code == 403
        form = await http.post("/api/v1/approvals", content=b"{}", headers={})
        assert form.status_code == 415
        rebound = await http.get("/api/v1/work-items", headers={"host": "evil.example"})
        assert rebound.status_code == 400
        assert (await http.post("/api/v1/setup/save", json={"x": 1})).status_code == 409


async def test_the_other_pages_have_something_to_show(harness: Harness) -> None:
    async with client(create_app(harness)) as http:
        for path in ("me", "agents", "events", "metrics", "setup/status", "evals/golden"):
            assert (await http.get(f"/api/v1/{path}")).status_code == 200, path
        csv = await http.get("/api/v1/events/export.csv")
        assert csv.text.startswith("created_at,")
        health = await http.get("/health")
        assert health.status_code == 503  # no runner here


async def test_an_old_ticket_from_another_project_does_not_break_the_board(
    harness: Harness,
) -> None:
    async with harness.sessions() as session:
        item = (await session.execute(select(WorkItem))).scalars().first()
        assert item is not None
        item.external_key = "OLD-7"
        await session.commit()
    async with client(create_app(harness, "sam")) as http:
        response = await http.get("/api/v1/work-items")
    assert response.status_code == 200
    assert "OLD-7" in [x["external_key"] for x in response.json()]


async def test_skills_and_tools_follow_the_chosen_service(harness: Harness) -> None:
    async with client(create_app(harness, "sam")) as http:
        first = (await http.get("/api/v1/skills-and-tools")).json()
        named = (await http.get("/api/v1/skills-and-tools?service=mobile-app")).json()
        missing = await http.get("/api/v1/skills-and-tools?service=nope")
    assert first["service"] == first["services"][0]
    assert named["service"] == "mobile-app" and "mobile-app" in named["services"]
    assert len(named["plan"]) >= 8 and named["connections"]
    assert {"name", "used_for", "access", "status"} == set(named["connections"][0])
    assert isinstance(named["skills"], list)
    assert missing.status_code == 404


async def test_setup_status_names_only_what_this_setup_needs(harness: Harness) -> None:
    async with client(create_app(harness, "sam")) as http:
        status = (await http.get("/api/v1/setup/status")).json()
    # local pull requests: no GitHub token is needed, and Langfuse is never required
    assert "a GitHub token" not in status["missing"]
    assert status["is_complete"] == (status["missing"] == [])


async def test_a_run_reports_the_time_the_agent_worked(harness: Harness) -> None:
    async with client(create_app(harness, "sam")) as http:
        run = (await detail(http))["runs"][0]
    assert run["agent_seconds"] is not None and run["agent_seconds"] >= 0


async def test_a_ticket_links_to_its_trace_only_when_langfuse_is_set_up(harness: Harness) -> None:
    async with client(create_app(harness, "sam")) as http:
        assert (await http.get("/api/v1/work-items")).json()[0]["trace_url"] is None
    on = {
        "langfuse_host": "http://localhost:3100",
        "langfuse_public_key": "pk",
        "langfuse_secret_key": "sk",
    }
    harness.settings = harness.settings.model_copy(update=on)
    async with client(create_app(harness, "sam")) as http:
        item = (await http.get("/api/v1/work-items")).json()[0]
    assert item["trace_url"].startswith("http://localhost:3100/project/adlc/traces/")


async def test_metrics_say_not_measured_instead_of_inventing_numbers(harness: Harness) -> None:
    async with client(create_app(harness)) as http:
        metrics = (await http.get("/api/v1/metrics")).json()
    for name in ("human_edit_rate", "escaped_bugs_per_story", "golden_eval_regressions"):
        assert metrics[name] is None, name
    assert metrics["ticket_to_pr_median_min"] is None  # no PR opened in this test world
    story = metrics["per_story"][0]
    assert story["minutes"] is None and story["evals_total"] is None


async def test_setup_status_names_the_jira_label_that_hands_a_bug_to_adlc(harness: Harness) -> None:
    async with client(create_app(harness)) as http:
        status = (await http.get("/api/v1/setup/status")).json()
    assert status["intake_label"] == harness.config.labels.intake


async def test_the_health_page_lists_each_check_and_never_fails_the_request(
    harness: Harness,
) -> None:
    async with client(create_app(harness)) as http:
        response = await http.get("/api/v1/health")
    assert response.status_code == 200  # problems are data here, unlike /health
    body = response.json()
    names = [check["name"] for check in body["checks"]]
    assert names[0] == "Runner" and "Stuck tickets" in names
    runner = body["checks"][0]
    assert runner["ok"] is False and "not running" in runner["detail"]  # no runner in tests
    assert body["ok"] is False


async def test_each_service_is_a_project_with_its_own_tickets(harness: Harness) -> None:
    async with client(create_app(harness)) as http:
        cards = (await http.get("/api/v1/projects")).json()
        everything = (await http.get("/api/v1/work-items")).json()
        assert [c["name"] for c in cards] == list(harness.config.services)
        waiting = everything[0]
        assert waiting["status"] == "waiting_approval" and waiting["service"]  # triage sorted it
        mine = next(c for c in cards if c["name"] == waiting["service"])
        assert mine["waiting_for_you"] >= 1 and mine["tickets"] >= 1
        assert sum(c["tickets"] for c in cards) <= len(everything)  # unsorted tickets have none

        only = (await http.get("/api/v1/work-items", params={"service": waiting["service"]})).json()
        assert only and all(x["service"] == waiting["service"] for x in only)
        other = (await http.get("/api/v1/work-items", params={"service": "nope"})).json()
        assert other == []
        empty = (await http.get("/api/v1/metrics", params={"service": "nope"})).json()
        assert empty["per_story"] == [] and empty["cost_per_story_usd"] is None


def test_a_placeholder_repo_says_it_is_not_set_up() -> None:
    from adlc.api.views import setup_problem
    from adlc.core.config import Service

    base = {
        "target_branch": "main",
        "release_tag_pattern": "v*",
        "error_source": {"kind": "sentry", "project": "x"},
        "test_command": ["pytest"],
        "lint_command": [],
        "typecheck_command": [],
        "blocked_paths": [],
        "approvers": [],
    }
    fake = Service.model_validate(base | {"repo": "your-org/x", "repo_path": "/nowhere"})
    assert setup_problem(fake) == "The repo in adlc.yaml is still a placeholder"
    real = Service.model_validate(base | {"repo": "me/x", "repo_path": "/nowhere"})
    assert setup_problem(real) == "No local clone at /nowhere"
    here = Service.model_validate(base | {"repo": "me/x", "repo_path": str(V2)})
    assert setup_problem(here) is None


async def test_settings_save_a_checked_change_and_log_who_made_it(
    harness: Harness, tmp_path: Path
) -> None:
    import shutil

    copy = tmp_path / "adlc.yaml"
    shutil.copy(V2 / "config" / "adlc.yaml", copy)
    harness.settings = harness.settings.model_copy(update={"adlc_config": str(copy)})
    async with client(create_app(harness, "sam")) as http:
        shown = (await http.get("/api/v1/settings")).json()
        assert "mobile-app" in shown["services"]
        assert all(set(k) == {"name", "set"} for k in shown["keys"])  # never a value

        bad = {"changes": [{"path": ["caps", "run_usd"], "value": "abc"}]}
        assert (await http.post("/api/v1/settings/check", json=bad)).json()["problems"]
        assert (await http.post("/api/v1/settings", json=bad)).status_code == 422

        good = {"changes": [{"path": ["caps", "day_usd"], "value": "31.00"}]}
        saved = await http.post("/api/v1/settings", json=good)
        assert saved.status_code == 200 and saved.json()["restart"] is True
        assert str(harness.config.caps.day_usd) == "31.00"  # the API uses it at once
        [entry] = (await http.get("/api/v1/settings/history")).json()
        assert entry["by"] == "sam" and entry["diff"][0]["new"] == "31.00"

        model = (await http.post("/api/v1/settings/test/model")).json()
        assert model["ok"] is True  # mock models need no key
        repo = await http.post("/api/v1/settings/test/repo", params={"service": "nope"})
        assert repo.status_code == 404
