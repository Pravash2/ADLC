"""A small stateful stand-in for Jira Data Center's REST v2, for httpx.MockTransport.

It answers only the calls the adapter makes, in Jira's real response shapes. Several
"people" can share one server: `transport(user)` makes calls on behalf of that user, which is
what the changelog records as the author.
"""

import json
import re
from typing import Any

import httpx

STATUSES = ["ready-for-agent", "In Progress", "Done"]


class FakeJira:
    def __init__(self, pat: str = "secret-pat") -> None:
        self.pat = pat
        self.issues: dict[str, dict[str, Any]] = {}
        self.comments: dict[str, list[str]] = {}
        self.histories: dict[str, list[dict[str, Any]]] = {}
        self.authors: dict[str, list[str]] = {}  # who wrote each comment
        self.requests: list[httpx.Request] = []

    def add_issue(
        self, key: str, summary: str, description: str, labels: list[str], status: str
    ) -> None:
        self.issues[key] = {
            "key": key,
            "fields": {
                "summary": summary,
                "description": description or None,  # Jira sends null for empty
                "labels": list(labels),
                "status": {"name": status},
            },
        }
        self.comments[key] = []
        self.authors[key] = []
        self.histories[key] = []

    def transport(self, user: str = "adlc-bot") -> httpx.MockTransport:
        return httpx.MockTransport(lambda request: self._handle(request, user))

    # ---- routing ----

    def _handle(self, request: httpx.Request, user: str) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("authorization") != f"Bearer {self.pat}":
            return httpx.Response(401, json={"errorMessages": ["not authenticated"]})
        path = request.url.path
        if path == "/rest/api/2/search":
            return self._search(request)
        match = re.fullmatch(r"/rest/api/2/issue/([^/]+)(/comment|/transitions)?", path)
        if match is None:
            return httpx.Response(404, json={"errorMessages": ["no such endpoint"]})
        key, tail = match.group(1), match.group(2)
        if key not in self.issues:
            return httpx.Response(404, json={"errorMessages": ["Issue does not exist"]})
        if tail == "/comment" and request.method == "GET":
            rows = [
                {"author": {"name": by}, "body": body}
                for by, body in zip(self.authors[key], self.comments[key], strict=True)
            ]
            newest_first = request.url.params.get("orderBy") == "-created"
            return httpx.Response(200, json={"comments": rows[::-1] if newest_first else rows})
        if tail == "/comment":
            self.authors[key].append(user)
            self.comments[key].append(json.loads(request.content)["body"])
            return httpx.Response(201, json={"id": "1"})
        if tail == "/transitions":
            return self._transitions(request, key)
        if request.method == "PUT":
            return self._update(request, key, user)
        return self._issue(request, key)

    # ---- endpoints ----

    def _search(self, request: httpx.Request) -> httpx.Response:
        jql = request.url.params["jql"]
        project = re.search(r'project = "([^"]*)"', jql)
        status = re.search(r'status = "([^"]*)"', jql)
        label = re.search(r'labels = "([^"]*)"', jql)
        assert project and status and label, f"unexpected JQL: {jql}"
        found = [
            issue
            for key, issue in self.issues.items()
            if key.startswith(project.group(1) + "-")
            and issue["fields"]["status"]["name"] == status.group(1)
            and label.group(1) in issue["fields"]["labels"]
        ]
        return httpx.Response(200, json={"issues": found, "total": len(found)})

    def _issue(self, request: httpx.Request, key: str) -> httpx.Response:
        body = json.loads(json.dumps(self.issues[key]))  # a copy: the caller cannot edit state
        if "changelog" in request.url.params.get("expand", ""):
            body["changelog"] = {"histories": self.histories[key]}
        return httpx.Response(200, json=body)

    def _update(self, request: httpx.Request, key: str, user: str) -> httpx.Response:
        labels: list[str] = self.issues[key]["fields"]["labels"]
        before = " ".join(sorted(labels))
        for op in json.loads(request.content)["update"]["labels"]:
            if "add" in op and op["add"] not in labels:
                labels.append(op["add"])
            if "remove" in op and op["remove"] in labels:
                labels.remove(op["remove"])
        after = " ".join(sorted(labels))
        if before != after:  # Jira writes a changelog entry only when something changed
            self.histories[key].append(
                {
                    "author": {"name": user},
                    "items": [{"field": "labels", "fromString": before, "toString": after}],
                }
            )
        return httpx.Response(204)

    def _transitions(self, request: httpx.Request, key: str) -> httpx.Response:
        options = [
            {"id": str(i), "to": {"name": name}} for i, name in enumerate(STATUSES, start=11)
        ]
        if request.method == "GET":
            return httpx.Response(200, json={"transitions": options})
        wanted = json.loads(request.content)["transition"]["id"]
        for option in options:
            if option["id"] == wanted:
                self.issues[key]["fields"]["status"] = {"name": option["to"]["name"]}
                return httpx.Response(204)
        return httpx.Response(400, json={"errorMessages": ["invalid transition"]})
