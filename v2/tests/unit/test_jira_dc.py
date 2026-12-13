"""Things only the Jira adapter has: the exact requests it sends, and how it fails."""

import httpx
import pytest

from adlc.adapters.tracker.jira_dc import JiraDCTracker, JiraError, make_client, quote
from adlc.core.models import LabelChange
from tests.fakes_jira import FakeJira


def make(server: FakeJira, pat: str | None = None) -> JiraDCTracker:
    client = make_client(
        "https://jira.example.com", pat or server.pat, transport=server.transport("adlc-bot")
    )
    return JiraDCTracker(client, "SCRUM", "ready-for-agent", "ready-for-agent")


def server_with_one_ticket() -> FakeJira:
    server = FakeJira()
    server.add_issue("SCRUM-1", "crash", "", ["ready-for-agent"], "ready-for-agent")
    return server


def test_quote_escapes_quotes_and_backslashes() -> None:
    assert quote("ready-for-agent") == '"ready-for-agent"'
    assert quote('a"b\\c') == '"a\\"b\\\\c"'


async def test_the_token_is_sent_as_a_bearer_header() -> None:
    server = server_with_one_ticket()
    await make(server).get("SCRUM-1")
    assert server.requests[0].headers["authorization"] == "Bearer secret-pat"


async def test_the_search_asks_for_this_project_status_and_label() -> None:
    server = server_with_one_ticket()
    await make(server).search_ready()
    jql = server.requests[0].url.params["jql"]
    assert 'project = "SCRUM"' in jql
    assert 'status = "ready-for-agent"' in jql
    assert 'labels = "ready-for-agent"' in jql


async def test_a_wrong_token_raises_instead_of_looking_like_an_empty_search() -> None:
    server = server_with_one_ticket()
    with pytest.raises(httpx.HTTPStatusError) as caught:
        await make(server, pat="wrong").search_ready()
    assert caught.value.response.status_code == 401
    assert "wrong" not in str(caught.value)  # the token must not leak into the error text


async def test_an_empty_description_becomes_an_empty_string() -> None:
    ticket = await make(server_with_one_ticket()).get("SCRUM-1")
    assert ticket.description == ""
    assert ticket.error_id is None


async def test_moving_to_a_status_jira_does_not_offer_raises() -> None:
    with pytest.raises(JiraError):
        await make(server_with_one_ticket()).transition("SCRUM-1", "Nonsense")


async def test_moving_to_the_current_status_sends_no_transition() -> None:
    server = server_with_one_ticket()
    await make(server).transition("SCRUM-1", "ready-for-agent")
    assert [r.method for r in server.requests] == ["GET"]  # only the status check


async def test_history_lists_each_change_with_its_author_in_order() -> None:
    server = server_with_one_ticket()
    bot = make(server)
    await bot.add_label("SCRUM-1", "adlc-picked")
    human = JiraDCTracker(
        make_client("https://jira.example.com", server.pat, transport=server.transport("sam")),
        "SCRUM",
        "ready-for-agent",
        "ready-for-agent",
    )
    await human.remove_label("SCRUM-1", "ready-for-agent")
    assert await bot.label_history("SCRUM-1") == [
        LabelChange(label="adlc-picked", action="added", by="adlc-bot"),
        LabelChange(label="ready-for-agent", action="removed", by="sam"),
    ]


def test_a_pasted_sentry_link_is_the_error_id_but_other_issue_links_are_not() -> None:
    from adlc.adapters.tracker.jira_dc import ticket_from

    def issue(description: str) -> dict[str, object]:
        fields = {"summary": "s", "description": description, "labels": [], "status": {"name": "x"}}
        return {"key": "SCRUM-1", "fields": fields}

    link = "Crash, see https://trinet.sentry.io/organizations/trinet/issues/4711/?project=2"
    assert ticket_from(issue(link)).error_id == "4711"
    assert ticket_from(issue("see https://github.com/org/repo/issues/12")).error_id is None
    assert (
        ticket_from(issue("Error ID: ABC-9 and https://s.sentry.io/issues/5/")).error_id == "ABC-9"
    )
