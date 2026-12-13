"""Jira Data Center over REST v2. Same Tracker port as the file tracker, so nothing else changes.

Auth is a Personal Access Token sent as `Authorization: Bearer <token>` (use the adlc-bot
service account, never a personal token). Data Center has no official MCP server, so we call
the REST API directly. Tests use httpx.MockTransport, so they never touch a network.

Known limits (fine for now): no retries on 429/5xx, and an issue's changelog is capped by Jira
at 100 entries, so label_history is complete only for tickets with fewer label changes.
"""

import re
from typing import Any

import httpx

from adlc.core.models import LabelChange, Ticket, TicketComment
from adlc.core.retry import RetryTransport

ERROR_ID = re.compile(r"Error ID:\s*([\w-]+)")  # Jira has no such field, so read it from the text
SENTRY_LINK = re.compile(r"https?://[^\s/]*sentry[^\s/]*/(?:[^\s]*/)?issues/(\d+)")  # a Sentry link
FIELDS = "summary,description,labels,status"


class JiraError(Exception):
    """Jira said no, or the request makes no sense (for example a status we cannot move to)."""


def make_client(
    base_url: str,
    pat: str,
    timeout: float = 30.0,
    transport: httpx.AsyncBaseTransport | None = None,  # tests pass a MockTransport here
) -> httpx.AsyncClient:
    """The one HTTP client: base URL and token set once, like an axios instance."""
    return httpx.AsyncClient(
        base_url=base_url,
        headers={"Authorization": f"Bearer {pat}", "Accept": "application/json"},
        timeout=timeout,
        transport=transport or RetryTransport(),
    )


def make_cookie_client(
    base_url: str,
    cookie: str,
    timeout: float = 30.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Sign in with a browser session cookie. Everything it does is done AS THAT PERSON, and it
    stops when the session ends. For trying things out; use a token for anything lasting."""
    return httpx.AsyncClient(
        base_url=base_url,
        headers={
            "Cookie": cookie,
            "Accept": "application/json",
            "X-Atlassian-Token": "no-check",  # without it Jira refuses cookie-signed writes
        },
        timeout=timeout,
        transport=transport or RetryTransport(),
    )


def quote(value: str) -> str:
    """A JQL string literal: values go inside double quotes, with \\ and " escaped."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def ticket_from(issue: dict[str, Any]) -> Ticket:
    fields = issue["fields"]
    description = fields.get("description") or ""  # Jira sends null for an empty description
    found = ERROR_ID.search(description) or SENTRY_LINK.search(description)
    return Ticket(
        key=issue["key"],
        summary=fields["summary"],
        description=description,
        labels=list(fields.get("labels") or []),
        status=fields["status"]["name"],
        error_id=found.group(1) if found else None,
    )


class JiraDCTracker:
    SEARCH = "/rest/api/2/search"

    def _who(self, author: dict[str, Any]) -> str:
        """The name approvals are checked against."""
        return str(author.get("name") or author.get("displayName") or "unknown")

    def __init__(
        self, client: httpx.AsyncClient, project: str, intake_status: str, intake_label: str
    ) -> None:
        self._client = client
        self._project = project
        self._status = intake_status
        self._label = intake_label

    async def _call(
        self, method: str, path: str, key: str | None = None, **kwargs: Any
    ) -> httpx.Response:
        response = await self._client.request(method, path, **kwargs)
        if response.status_code == 404 and key is not None:
            raise KeyError(key)  # same as the file tracker: an unknown ticket is a KeyError
        response.raise_for_status()  # 401, 403, 5xx ... become an exception, never a silent pass
        return response

    async def search_ready(self) -> list[Ticket]:
        jql = (
            f"project = {quote(self._project)} AND status = {quote(self._status)} "
            f"AND labels = {quote(self._label)} ORDER BY created ASC"
        )
        response = await self._call(
            "GET",
            self.SEARCH,
            params={"jql": jql, "fields": FIELDS, "maxResults": 50},
        )
        return [ticket_from(issue) for issue in response.json()["issues"]]

    async def get(self, key: str) -> Ticket:
        response = await self._call(
            "GET", f"/rest/api/2/issue/{key}", key, params={"fields": FIELDS}
        )
        return ticket_from(response.json())

    async def comment(self, key: str, body: str) -> None:
        await self._call("POST", f"/rest/api/2/issue/{key}/comment", key, json={"body": body})

    async def comment_history(self, key: str) -> list[TicketComment]:
        response = await self._call(
            "GET",
            f"/rest/api/2/issue/{key}/comment",
            key,
            params={"orderBy": "-created", "maxResults": 100},  # the newest 100
        )
        found = []
        for entry in reversed(response.json().get("comments", [])):  # back to oldest first
            by = self._who(entry.get("author") or {})
            found.append(TicketComment(by=by, body=entry.get("body") or ""))
        return found

    async def add_label(self, key: str, label: str) -> None:
        # Jira ignores an "add" for a label the ticket already has, so this is safe to repeat.
        await self._call(
            "PUT", f"/rest/api/2/issue/{key}", key, json={"update": {"labels": [{"add": label}]}}
        )

    async def remove_label(self, key: str, label: str) -> None:
        await self._call(
            "PUT", f"/rest/api/2/issue/{key}", key, json={"update": {"labels": [{"remove": label}]}}
        )

    async def transition(self, key: str, status: str) -> None:
        """Move to `status`. Jira moves by transition id, so first ask which ids are possible."""
        if (await self.get(key)).status == status:
            return  # already there: nothing to do (same as the file tracker)
        path = f"/rest/api/2/issue/{key}/transitions"
        options = (await self._call("GET", path, key)).json()["transitions"]
        for option in options:
            if option["to"]["name"] == status:
                await self._call("POST", path, key, json={"transition": {"id": option["id"]}})
                return
        raise JiraError(f"{key} cannot move to {status!r} from its current status")

    async def label_history(self, key: str) -> list[LabelChange]:
        response = await self._call(
            "GET",
            f"/rest/api/2/issue/{key}",
            key,
            params={"expand": "changelog", "fields": "labels"},
        )
        changes: list[LabelChange] = []
        for entry in response.json().get("changelog", {}).get("histories", []):
            by = self._who(entry.get("author") or {})
            for item in entry["items"]:
                if item["field"] != "labels":
                    continue
                before = set((item.get("fromString") or "").split())  # "a b c" -> {a, b, c}
                after = set((item.get("toString") or "").split())
                changes += [
                    LabelChange(label=x, action="added", by=by) for x in sorted(after - before)
                ]
                changes += [
                    LabelChange(label=x, action="removed", by=by) for x in sorted(before - after)
                ]
        return changes


class JiraCloudTracker(JiraDCTracker):
    """Jira Cloud over REST: used with the cookie sign-in."""

    SEARCH = "/rest/api/2/search/jql"  # Cloud removed /search

    def _who(self, author: dict[str, Any]) -> str:
        # A display name is free text that anyone can copy, so it must never approve.
        return str(author.get("accountId") or "unknown")
