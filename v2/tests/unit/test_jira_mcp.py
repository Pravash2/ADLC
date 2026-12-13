"""The Jira MCP tracker against a fake server shaped like Atlassian's replies."""

import json
from typing import Any

import pytest

from adlc.adapters.tracker.jira_dc import JiraError
from adlc.adapters.tracker.jira_mcp import JiraMCPTracker, NotFound, read_reply

BOT = {"accountId": "abc123", "displayName": "agent"}  # a name anyone could copy


class Server:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.labels = ["ready-for-agent"]
        self.status = "ready-for-agent"
        self.history: list[dict[str, Any]] = []

    def issue(self) -> dict[str, Any]:
        fields = {"summary": "s", "description": "Error ID: e-1", "labels": list(self.labels),
                  "status": {"name": self.status}}  # fmt: skip
        return {"key": "SCRUM-99", "fields": fields}

    async def __call__(self, tool: str, args: dict[str, Any]) -> Any:
        self.calls.append((tool, args))
        assert args["cloudId"] == "x.atlassian.net"
        if args.get("issueIdOrKey") == "SCRUM-0":
            raise NotFound("no such issue")
        if tool == "searchJiraIssuesUsingJql":
            return {"issues": [self.issue()]}
        if tool == "getJiraIssue":
            return self.issue()
        if tool == "editJiraIssue":
            self.labels = args["fields"][0]["value"]
        if tool == "transitionJiraIssue":
            self.status = args["targetStatus"]["name"]
        if tool == "listJiraIssueComments":
            newest_first = [{"author": BOT, "body": "two"}, {"author": None, "body": "one"}]
            return {"comments": newest_first}
        if tool == "executeRead":
            start = args["inputs"]["startAt"]
            return {"values": self.history[start : start + 1], "isLast": start >= 1}
        return {}

    def names(self) -> list[str]:
        return [tool for tool, _ in self.calls]


def tracker(server: Server) -> JiraMCPTracker:
    return JiraMCPTracker(server, "x.atlassian.net", "SCRUM", "ready-for-agent", "ready-for-agent")


async def test_search_asks_for_the_status_and_the_label() -> None:
    server = Server()
    found = await tracker(server).search_ready()
    assert [(t.key, t.error_id) for t in found] == [("SCRUM-99", "e-1")]
    jql = server.calls[0][1]["jql"]
    assert 'status = "ready-for-agent"' in jql and 'labels = "ready-for-agent"' in jql


async def test_labels_keep_the_others_and_are_written_only_when_they_change() -> None:
    server = Server()
    jira = tracker(server)
    await jira.add_label("SCRUM-99", "adlc-picked")
    assert server.labels == ["ready-for-agent", "adlc-picked"]
    await jira.add_label("SCRUM-99", "adlc-picked")
    await jira.remove_label("SCRUM-99", "not-there")
    assert server.names().count("editJiraIssue") == 1
    await jira.remove_label("SCRUM-99", "adlc-picked")
    assert server.labels == ["ready-for-agent"]


async def test_a_move_to_the_same_status_does_nothing() -> None:
    server = Server()
    await tracker(server).transition("SCRUM-99", "ready-for-agent")
    assert "transitionJiraIssue" not in server.names()
    await tracker(server).transition("SCRUM-99", "Done")
    assert server.status == "Done"


async def test_people_are_account_ids_across_every_history_page() -> None:
    server = Server()
    server.history = [
        {"author": BOT, "items": [{"field": "labels", "toString": "a b"}]},
        {"author": BOT, "items": [{"field": "status", "toString": "Done"},
                                  {"field": "labels", "fromString": "a b", "toString": "b"}]},
    ]  # fmt: skip
    jira = tracker(server)
    changes = await jira.label_history("SCRUM-99")
    assert [(c.label, c.action, c.by) for c in changes] == [
        ("a", "added", "abc123"),
        ("b", "added", "abc123"),
        ("a", "removed", "abc123"),
    ]
    comments = await jira.comment_history("SCRUM-99")
    assert [(c.by, c.body) for c in comments] == [("unknown", "one"), ("abc123", "two")]


async def test_an_unknown_ticket_is_a_key_error() -> None:
    with pytest.raises(KeyError):
        await tracker(Server()).get("SCRUM-0")


def test_a_failed_reply_always_raises() -> None:
    assert read_reply(False, json.dumps({"data": {"a": 1}})) == {"a": 1}
    with pytest.raises(NotFound):
        read_reply(True, json.dumps({"error": True, "message": "gone", "statusCode": 404}))
    with pytest.raises(JiraError, match="nope"):
        read_reply(False, json.dumps({"error": True, "message": "nope", "statusCode": 400}))
    with pytest.raises(JiraError, match="Unauthorized"):
        read_reply(True, "Unauthorized")
