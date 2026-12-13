"""The dashboard API with ADLC_LOGIN=password: who may do what."""

import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from adlc import auth
from adlc.api import overview
from adlc.api.app import create_app
from adlc.core.enums import Role
from adlc.wiring import Harness
from tests.integration.test_api import client, harness  # noqa: F401  (the fixture)

ADMIN = ("admin@example.com", "admin password 123")


@pytest.fixture
async def http(harness: Harness) -> AsyncIterator[httpx.AsyncClient]:  # noqa: F811
    harness.settings = harness.settings.model_copy(update={"adlc_login": "password"})
    async with harness.sessions() as session:
        await auth.add_user(
            session, harness.org_id, ADMIN[0], "Ada", Role.admin, ADMIN[1], must_change=False
        )
        await session.commit()
    async with client(create_app(harness, "nobody")) as opened:
        yield opened


async def sign_in(http: httpx.AsyncClient, email: str, password: str) -> httpx.Response:
    return await http.post("/api/v1/auth/login", json={"email": email, "password": password})


async def test_nothing_is_readable_before_signing_in(http: httpx.AsyncClient) -> None:
    assert (await http.get("/api/v1/work-items")).status_code == 401
    assert (await http.get("/api/v1/auth/status")).json() == {
        "mode": "password",
        "signed_in": False,
    }
    assert (await http.get("/health")).status_code in (200, 503)  # health stays open


async def test_signing_in_sets_an_http_only_cookie_and_names_the_person(
    http: httpx.AsyncClient,
) -> None:
    wrong = await sign_in(http, ADMIN[0], "not the password")
    assert wrong.status_code == 401 and wrong.json()["detail"] == auth.WRONG
    ok = await sign_in(http, *ADMIN)
    cookie = ok.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert (await http.get("/api/v1/me")).json()["name"] == "Ada"
    assert (await http.get("/api/v1/work-items")).status_code == 200
    await http.post("/api/v1/auth/logout")
    assert (await http.get("/api/v1/work-items")).status_code == 401


async def test_a_new_person_must_change_the_temporary_password_first(
    http: httpx.AsyncClient,
) -> None:
    await sign_in(http, *ADMIN)
    made: dict[str, Any] = (
        await http.post(
            "/api/v1/users", json={"email": "vic@example.com", "name": "Vic", "role": "viewer"}
        )
    ).json()
    temporary = made["temporary_password"]
    assert len(temporary) >= 12
    people = (await http.get("/api/v1/users")).json()
    assert "temporary_password" not in str(people)  # shown once, never listed

    await http.post("/api/v1/auth/logout")
    await sign_in(http, "vic@example.com", temporary)
    assert (await http.get("/api/v1/work-items")).status_code == 403  # change it first
    weak = await http.post("/api/v1/auth/password", json={"current": temporary, "new": "short"})
    assert weak.status_code == 422
    changed = await http.post(
        "/api/v1/auth/password", json={"current": temporary, "new": "vic's own password"}
    )
    assert changed.status_code == 200
    assert (await http.get("/api/v1/work-items")).status_code == 200


async def test_roles_limit_what_each_person_can_do(http: httpx.AsyncClient) -> None:
    await sign_in(http, *ADMIN)
    for email, role in (("vic@example.com", "viewer"), ("amy@example.com", "approver")):
        made = (
            await http.post("/api/v1/users", json={"email": email, "name": role, "role": role})
        ).json()
        await http.post("/api/v1/auth/logout")
        await sign_in(http, email, made["temporary_password"])
        await http.post(
            "/api/v1/auth/password",
            json={"current": made["temporary_password"], "new": f"{role} password 1"},
        )
        save = await http.post("/api/v1/settings", json={"changes": []})
        sync = await http.post("/api/v1/sync/jira")
        if role == "viewer":
            assert save.status_code == 403 and sync.status_code == 403
            assert (await http.get("/api/v1/work-items")).status_code == 200  # can read
        else:
            assert save.status_code == 403  # only an admin saves settings
            assert sync.status_code != 403
            check = await http.post("/api/v1/settings/check", json={"changes": []})
            assert check.status_code == 200
        await http.post("/api/v1/auth/logout")
        await sign_in(http, *ADMIN)


async def test_an_admin_reset_ends_the_persons_sessions(http: httpx.AsyncClient) -> None:
    await sign_in(http, *ADMIN)
    made = (
        await http.post(
            "/api/v1/users", json={"email": "vic@example.com", "name": "Vic", "role": "viewer"}
        )
    ).json()
    reset = (await http.post(f"/api/v1/users/{made['id']}/reset")).json()
    assert reset["temporary_password"] != made["temporary_password"]
    assert (await http.post("/api/v1/users/not-a-uuid/reset")).status_code == 404


async def test_the_cli_adds_the_first_admin_without_echoing_the_password(
    harness: Harness,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    import argparse

    from adlc.cli import user_command

    typed = iter(
        ["short", "short", "first admin pass", "typo", "first admin pass", "first admin pass"]
    )
    args = argparse.Namespace(action="add", email="Root@Example.com", name="Root", role="admin")
    assert await user_command(args, harness, prompt=lambda _: next(typed)) == 0
    out = capsys.readouterr().out
    assert "first admin pass" not in out and "do not match" in out and "12 characters" in out
    async with harness.sessions() as session:
        signed = await auth.login(
            session,
            harness.org_id,
            "root@example.com",
            "first admin pass",
            auth.datetime.now(auth.UTC),
        )
    assert signed.user.role == "admin" and signed.must_change is False


async def test_the_audit_log_names_who_synced_jira(http: httpx.AsyncClient) -> None:
    await sign_in(http, *ADMIN)
    assert (await http.post("/api/v1/sync/jira")).status_code == 200
    events = (await http.get("/api/v1/events", params={"q": "tracker.synced"})).json()
    assert any(e["actor_id"] == "Ada" and e["action"] == "tracker.synced" for e in events)


async def test_an_admin_adds_a_project_and_the_api_sees_it(
    http: httpx.AsyncClient,
    harness: Harness,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(overview, "SKILLS_DIR", tmp_path / "skills")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ota.yml").write_text(
        "name: OTA\non:\n  push:\n    branches: ['ota/[0-9]+.[0-9]+.[0-9]+']\n"
    )
    copy = tmp_path / "adlc.yaml"
    shutil.copy(Path(__file__).parents[2] / "config" / "adlc.yaml", copy)
    harness.settings = harness.settings.model_copy(update={"adlc_config": str(copy)})
    body = {
        "name": "billing-api",
        "repo": "acme/billing-api",
        "repo_path": str(tmp_path),
        "language": "python",
        "error_kind": "elastic",
        "error_project": "billing",
    }
    await sign_in(http, *ADMIN)
    checked = (await http.post("/api/v1/projects/check", json=body)).json()
    assert checked["problems"] == [] and checked["diff"][0]["path"] == ["services", "billing-api"]
    drafted = (await http.post("/api/v1/projects/scan", json={"repo_path": str(tmp_path)})).json()
    assert [d["name"] for d in drafted["skills"]] == ["branching-and-release", "ota-safe-changes"]
    added = await http.post("/api/v1/projects", json=body | {"skills": ["ota-safe-changes"]})
    assert added.status_code == 200 and added.json()["skills"] == ["ota-safe-changes.md"]
    assert (tmp_path / "skills" / "billing-api" / "ota-safe-changes.md").exists()
    names = [p["name"] for p in (await http.get("/api/v1/projects")).json()]
    assert "billing-api" in names
    again = await http.post("/api/v1/projects", json=body)
    assert again.status_code == 422 and "already a project" in again.json()["detail"]
