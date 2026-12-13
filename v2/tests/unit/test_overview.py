"""The skills-and-tools view: worked out from config, settings and the skill files."""

from pathlib import Path

import pytest

from adlc.api.overview import connections_for, load_skills, plan_for, skills_text
from adlc.core.config import load_config
from adlc.core.settings import Settings


def settings(**values: str) -> Settings:
    empty = dict.fromkeys(("sentry_auth_token", "openai_api_key", "anthropic_api_key"))
    return Settings(_env_file=None, database_url="postgresql://x", **empty | values)  # type: ignore[call-arg, arg-type]


def test_skills_are_the_markdown_files_of_that_service(tmp_path: Path) -> None:
    (tmp_path / "mobile-app").mkdir()
    (tmp_path / "mobile-app" / "b.md").write_text("# B\nrule b")
    (tmp_path / "mobile-app" / "a.md").write_text("# A\nrule a")
    (tmp_path / "mobile-app" / "notes.txt").write_text("not a skill")
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "x.md").write_text("elsewhere")
    found = load_skills(tmp_path, "mobile-app")
    assert [s["file"] for s in found] == ["a.md", "b.md"]
    assert load_skills(tmp_path, "no-such-service") == []
    text = skills_text(found)
    assert "## a.md" in text and "rule b" in text and "elsewhere" not in text
    assert skills_text([]) == ""


def test_the_skills_text_is_capped(tmp_path: Path) -> None:
    big = [{"file": "big.md", "body": "x" * 50_000}]
    assert len(skills_text(big)) <= 6000


def test_the_plan_names_this_services_own_commands_and_branch() -> None:
    config = load_config()
    plan = plan_for(config, "mobile-app")
    assert [s["n"] for s in plan] == [str(i) for i in range(1, len(plan) + 1)]
    detail = " ".join(s["detail"] for s in plan)
    service = config.services["mobile-app"]
    assert service.target_branch in detail and "jest" in detail
    assert "pytest" not in detail  # a Node project is not told about pytest
    assert [s["name"] for s in plan if s["tag"] == "Gate"] == [
        "Gate 1: approve the analysis",
        "Gate 2: merge",
    ]


@pytest.mark.parametrize(("key", "status"), [(None, "Not set up"), ("k", "Configured")])
def test_a_model_provider_is_configured_only_with_its_key(key: str | None, status: str) -> None:
    config = load_config()
    values = {"openai_api_key": key} if key else {}
    rows = connections_for(
        settings(**values), config, config.services["mobile-app"], "mcp", True, False
    )
    by_name = {r["name"]: r for r in rows}
    providers = {m.provider for m in config.models.values()}
    if "openai" in providers:
        assert by_name["Openai"]["status"] == status
    assert by_name["Jira (mcp)"]["status"] == "Configured"


def test_an_error_source_that_a_report_ticket_does_not_need_says_so() -> None:
    config = load_config()
    service = config.services["mobile-app"].model_copy(update={"accept_reports": True})
    rows = connections_for(settings(), config, service, "mcp", True, False)
    assert next(r for r in rows if r["name"] == "Sentry")["status"] == "Not used"
    assert not any(r["name"] == "GitHub" for r in rows) or config.pull_requests == "github"
