"""JIRA_AUTH picks how Jira is reached, and the cookie sign-in works the Cloud way."""

import socket
from pathlib import Path

import httpx
import pytest

from adlc.adapters.tracker.jira_dc import JiraCloudTracker, make_cookie_client
from adlc.core.settings import Settings
from adlc.wiring import SetupError, jira_mode

TOKEN = {"jira_email": "me@x.com", "jira_api_token": "t"}


def settings(**values: str) -> Settings:
    empty = dict.fromkeys(("jira_email", "jira_api_token", "jira_pat", "jira_cookie"))
    base = {"database_url": "postgresql://x", "jira_url": "https://x.atlassian.net"}
    return Settings(_env_file=None, **base | empty | {"jira_auth": ""} | values)


@pytest.mark.parametrize(
    ("values", "mode"),
    [
        (TOKEN, "mcp"),
        ({"jira_pat": "p"}, "pat"),
        ({}, ""),
        ({"jira_cookie": "a=b"}, ""),  # a cookie lying about is never used by accident
        (TOKEN | {"jira_cookie": "a=b", "jira_auth": "cookie"}, "cookie"),
        (TOKEN | {"jira_url": ""}, ""),
    ],
)
def test_the_switch(values: dict[str, str], mode: str) -> None:
    assert jira_mode(settings(**values)) == mode


def test_a_switch_without_its_secret_says_what_is_missing() -> None:
    with pytest.raises(SetupError, match="JIRA_COOKIE"):
        jira_mode(settings(jira_auth="cookie", **TOKEN))


async def test_the_cookie_is_sent_to_the_cloud_search_address() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"issues": [], "isLast": True})

    client = make_cookie_client(
        "https://x.atlassian.net", "a=b; c=d", transport=httpx.MockTransport(handle)
    )
    async with client:
        await JiraCloudTracker(client, "SCRUM", "s", "l").search_ready()
    assert seen[0].url.path == "/rest/api/2/search/jql"
    assert seen[0].headers["Cookie"] == "a=b; c=d"
    assert seen[0].headers["X-Atlassian-Token"] == "no-check"
    assert "Authorization" not in seen[0].headers


def test_tests_never_see_the_real_env_file() -> None:
    loaded = Settings()  # type: ignore[call-arg]
    assert loaded.jira_api_token is None and loaded.openai_api_key is None
    with pytest.raises(OSError, match="may not use the internet"):
        socket.getaddrinfo("api.openai.com", 443)


@pytest.mark.parametrize("name", ["GITHUB_TOKEN", "ADLC_GITHUB_TOKEN"])
def test_the_github_token_can_use_either_name(tmp_path: Path, name: str) -> None:
    env = tmp_path / ".env"
    env.write_text(f"DATABASE_URL=postgresql://x\n{name}=abc\n")
    token = Settings(_env_file=env).github_token  # type: ignore[call-arg]
    assert token is not None and token.get_secret_value() == "abc"
