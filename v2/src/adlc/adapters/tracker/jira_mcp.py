"""Jira Cloud through Atlassian's MCP server. The same Tracker port as the other trackers.

Sign-in is HTTP basic with the account's email and an API token that has the Jira
"agent-interface" scopes. People are known by account id: a display name is free text that
anyone can copy, so it must never approve anything.

Each call opens its own MCP session. That is a few more round trips, and nothing to keep alive
or share between tasks in a process that runs for days. Tests pass a fake `call`.
"""

import base64
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2  # ships with the `mcp` package, which takes this kind of client
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from adlc.adapters.tracker.jira_dc import FIELDS, JiraError, quote, ticket_from
from adlc.core.models import LabelChange, Ticket, TicketComment

MCP_URL = "https://mcp.atlassian.com/v2/mcp"
HISTORY_PAGE = 50  # the most the changelog tool gives at once
MAX_PAGES = 20

# (tool name, arguments) -> the reply's data. Like a typed fetch wrapper.
Call = Callable[[str, dict[str, Any]], Awaitable[Any]]


class NotFound(JiraError):
    pass


def read_reply(is_error: bool, text: str) -> Any:
    """The `data` of a tool reply, or an exception: a failure is never a silent pass."""
    try:
        body = json.loads(text)
    except ValueError:
        body = None
    failed = is_error or (isinstance(body, dict) and bool(body.get("error")))
    if failed:
        said = body.get("message") if isinstance(body, dict) else text
        if isinstance(body, dict) and body.get("statusCode") == 404:
            raise NotFound(str(said)[:300])
        raise JiraError(f"Jira refused: {str(said)[:300]}")
    return body.get("data", body) if isinstance(body, dict) else body


def mcp_call(email: str, api_token: str, url: str = MCP_URL) -> Call:
    basic = base64.b64encode(f"{email}:{api_token}".encode()).decode()

    async def call(tool: str, arguments: dict[str, Any]) -> Any:
        headers = {"Authorization": f"Basic {basic}"}
        timeout = httpx2.Timeout(30.0, read=120.0)
        # `async with` closes the connection even if the call fails, like try/finally
        async with (
            httpx2.AsyncClient(headers=headers, timeout=timeout) as http,
            Client(streamable_http_client(url, http_client=http)) as client,
        ):
            result = await client.call_tool(tool, arguments)
        text = "".join(getattr(part, "text", "") for part in result.content)
        return read_reply(bool(result.is_error), text)

    return call


class JiraMCPTracker:
    def __init__(
        self, call: Call, site: str, project: str, intake_status: str, intake_label: str
    ) -> None:
        self._call = call
        self._site = site  # e.g. name.atlassian.net: the tools accept it as the cloudId
        self._project = project
        self._status = intake_status
        self._label = intake_label

    async def _tool(self, tool: str, key: str | None = None, **arguments: Any) -> Any:
        if key is not None:
            arguments["issueIdOrKey"] = key
        try:
            return await self._call(tool, {"cloudId": self._site, **arguments})
        except NotFound:
            if key is None:
                raise
            raise KeyError(key) from None  # same as the other trackers

    async def search_ready(self) -> list[Ticket]:
        jql = (
            f"project = {quote(self._project)} AND status = {quote(self._status)} "
            f"AND labels = {quote(self._label)} ORDER BY created ASC"
        )
        found = await self._tool(
            "searchJiraIssuesUsingJql",
            jql=jql,
            fields=FIELDS.split(","),
            view="full",
            maxResults=50,
        )
        return [ticket_from(issue) for issue in found["issues"]]

    async def get(self, key: str) -> Ticket:
        issue = await self._tool("getJiraIssue", key, fields=FIELDS.split(","), view="full")
        return ticket_from(issue)

    async def comment(self, key: str, body: str) -> None:
        await self._tool(
            "addOrEditJiraIssueComment", key, commentBody=body, contentFormat="markdown"
        )

    async def comment_history(self, key: str) -> list[TicketComment]:
        found = await self._tool(
            "listJiraIssueComments", key, orderBy="-created", maxResults=100, view="full"
        )
        return [
            TicketComment(by=who(entry.get("author")), body=entry.get("body") or "")
            for entry in reversed(found.get("comments", []))  # back to oldest first
        ]

    async def _set_labels(self, key: str, change: Callable[[list[str]], list[str]]) -> None:
        # The tool replaces the whole list, so read it first and write only if it differs.
        before = (await self.get(key)).labels
        after = change(before)
        if after != before:
            await self._tool("editJiraIssue", key, fields=[{"id": "labels", "value": after}])

    async def add_label(self, key: str, label: str) -> None:
        await self._set_labels(key, lambda have: have if label in have else [*have, label])

    async def remove_label(self, key: str, label: str) -> None:
        await self._set_labels(key, lambda have: [x for x in have if x != label])

    async def transition(self, key: str, status: str) -> None:
        if (await self.get(key)).status == status:
            return
        await self._tool("transitionJiraIssue", key, targetStatus={"name": status})

    async def label_history(self, key: str) -> list[LabelChange]:
        changes: list[LabelChange] = []
        start = 0
        for _ in range(MAX_PAGES):
            page = await self._call(
                "executeRead",
                {
                    "cloudId": self._site,
                    "name": "listJiraIssueChangelogs",
                    "inputs": {"issueIdOrKey": key, "startAt": start, "maxResults": HISTORY_PAGE},
                },
            )
            entries = page.get("values", [])
            for entry in entries:  # oldest first
                changes += label_changes(entry)
            start += len(entries)
            if page.get("isLast", True) or not entries:
                return changes
        raise JiraError(f"{key} has too long a history to read safely")


def who(author: dict[str, Any] | None) -> str:
    return str((author or {}).get("accountId") or "unknown")


def label_changes(entry: dict[str, Any]) -> list[LabelChange]:
    by = who(entry.get("author"))
    found: list[LabelChange] = []
    for item in entry.get("items", []):
        if item.get("field") != "labels":
            continue
        before = set((item.get("fromString") or "").split())  # each side is the whole set
        after = set((item.get("toString") or "").split())
        found += [LabelChange(label=x, action="added", by=by) for x in sorted(after - before)]
        found += [LabelChange(label=x, action="removed", by=by) for x in sorted(before - after)]
    return found
