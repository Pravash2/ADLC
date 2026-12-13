"""Log lines from Elasticsearch (or OpenSearch: the _search call is the same).

Read-only on purpose: the only request this file ever sends is `POST /<index>/_search`, with an
API key that can only read one index pattern. Three limits keep it safe and small:
  - `_source` is an allowlist (time, message, level, trace id), so fields that hold the
    assistant's conversation text never leave Elasticsearch;
  - only the +-15 minutes around the first sighting, matched by the error id or trace id;
  - the lines are then deduped and cut to the top 50 by the same `select_logs` the fixture
    source's data goes through, and the message text is redacted.
Tests use httpx.MockTransport with recorded responses, so they never touch a network.
"""

import re
from datetime import timedelta
from typing import Any

import httpx

from adlc.core.models import ErrorEvent, LogLine
from adlc.core.retry import RetryTransport
from adlc.evidence.select import parse_ts, select_logs
from adlc.ports import SourceError
from adlc.privacy.redact import redact_text

INDEX_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._*,-]*$")  # no "/" or "?": it goes into the URL
SOURCE_FIELDS = ["@timestamp", "message", "log.level", "trace.id"]
FETCH = 200  # read more than we keep: dedupe and ranking happen after


class ElasticError(SourceError):
    pass


def make_client(
    base_url: str,
    api_key: str,
    timeout: float = 30.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=base_url,
        headers={"Authorization": f"ApiKey {api_key}", "Accept": "application/json"},
        timeout=timeout,
        transport=transport or RetryTransport(retry_posts=True),
    )


def build_query(event: ErrorEvent, minutes: int) -> dict[str, Any] | None:
    """The search body, or None when the event has no usable time (then we cannot window)."""
    centre = parse_ts(event.first_seen)
    if centre is None:
        return None
    window = timedelta(minutes=minutes)
    return {
        "size": FETCH,
        "_source": SOURCE_FIELDS,
        "sort": [{"@timestamp": "asc"}],
        "query": {
            "bool": {
                "filter": [
                    {
                        "range": {
                            "@timestamp": {
                                "gte": (centre - window).isoformat(),
                                "lte": (centre + window).isoformat(),
                            }
                        }
                    }
                ],
                "should": [
                    {"term": {"error.id": event.error_id}},
                    {"term": {"trace.id": event.error_id}},
                ],
                "minimum_should_match": 1,
            }
        },
    }


def pick(source: dict[str, Any], path: str) -> Any:
    """`log.level` may arrive flat ({"log.level": x}) or nested ({"log": {"level": x}})."""
    if path in source:
        return source[path]
    node: Any = source
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def lines_from(response: dict[str, Any]) -> list[LogLine]:
    lines: list[LogLine] = []
    for hit in response.get("hits", {}).get("hits", []):
        source = hit.get("_source") or {}
        ts, message = pick(source, "@timestamp"), pick(source, "message")
        if not isinstance(ts, str) or not isinstance(message, str):
            continue  # a hit we cannot read is skipped, not a crash
        lines.append(
            LogLine(
                ts=ts,
                level=str(pick(source, "log.level") or "info"),
                message=redact_text(message),
                trace_id=str(pick(source, "trace.id") or ""),
            )
        )
    return lines


class ElasticLogSource:
    def __init__(
        self, client: httpx.AsyncClient, index: str, minutes: int = 15, limit: int = 50
    ) -> None:
        if not INDEX_PATTERN.match(index):
            raise ValueError(f"not a safe index pattern: {index!r}")
        self._client, self._index = client, index
        self._minutes, self._limit = minutes, limit

    async def logs_for(self, event: ErrorEvent) -> list[LogLine]:
        body = build_query(event, self._minutes)
        if body is None:
            return []
        response = await self._client.post(f"/{self._index}/_search", json=body)
        if response.status_code != 200:
            raise ElasticError(f"Elasticsearch answered {response.status_code}")
        try:
            lines = lines_from(response.json())
        except ValueError as exc:  # not JSON
            raise ElasticError("Elasticsearch sent something that is not JSON") from exc
        return select_logs(lines, event.first_seen, self._minutes, self._limit)

    async def search(self, query: str, around: str, hours: int) -> list[LogLine]:
        """Free-text search for the RCA agent: lines whose message has the phrase."""
        centre = parse_ts(around)
        if centre is None or not query.strip():
            return []
        window = timedelta(hours=hours)
        body = {
            "size": FETCH,
            "_source": SOURCE_FIELDS,
            "sort": [{"@timestamp": "asc"}],
            "query": {
                "bool": {
                    "filter": [
                        {
                            "range": {
                                "@timestamp": {
                                    "gte": (centre - window).isoformat(),
                                    "lte": (centre + window).isoformat(),
                                }
                            }
                        },
                        {"match_phrase": {"message": query}},
                    ]
                }
            },
        }
        response = await self._client.post(f"/{self._index}/_search", json=body)
        if response.status_code != 200:
            raise ElasticError(f"Elasticsearch answered {response.status_code}")
        try:
            lines = lines_from(response.json())
        except ValueError as exc:
            raise ElasticError("Elasticsearch sent something that is not JSON") from exc
        return select_logs(lines, around, hours * 60, 100)
