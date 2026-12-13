"""One span per stage in Langfuse: how long, which model, how many tokens, what it cost. (9.2)

It wraps the Recorder, so the graph does not know tracing exists. Only numbers, names and exit
codes are sent: no ticket text, no code, no logs. A tracing problem never stops a run.

Spans go as OpenTelemetry JSON over HTTP (what Langfuse accepts), so no new package is needed.
"""

import hashlib
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from adlc.core.enums import ArtifactKind, Decision, Gate
from adlc.ports import Recorder
from adlc.privacy.redact import redact_text

OTLP_PATH = "/api/public/otel/v1/traces"
USAGE_KEYS = {
    "input_tokens": "input",
    "output_tokens": "output",
    "cache_read_tokens": "cache_read_input_tokens",
    "cache_write_tokens": "cache_creation_input_tokens",
}
NOTES = ("exit_reason", "outcome", "rca_stop")


def trace_id(org: str, ticket: str) -> str:
    """The same ticket always lands in the same trace, across restarts."""
    return hashlib.sha256(f"{org}:{ticket}".encode()).hexdigest()[:32]


def trace_url(host: str, project: str, org: str, ticket: str) -> str:
    """Where Langfuse shows this ticket's trace."""
    return f"{host.rstrip('/')}/project/{project}/traces/{trace_id(org, ticket)}"


def attribute(key: str, value: str) -> dict[str, Any]:
    return {"key": key, "value": {"stringValue": value}}


def span_body(
    org: str, ticket: str, node: str, detail: dict[str, Any], end_ns: int
) -> dict[str, Any]:
    seconds = float(detail.get("seconds", 0))
    attributes = [
        attribute("langfuse.trace.name", ticket),
        attribute("langfuse.session.id", ticket),
        attribute("langfuse.observation.type", "generation" if "model" in detail else "span"),
    ]
    if "model" in detail:
        usage = {ours: detail[theirs] for theirs, ours in USAGE_KEYS.items() if theirs in detail}
        attributes += [
            attribute("langfuse.observation.model.name", str(detail["model"])),
            attribute("langfuse.observation.usage_details", json.dumps(usage)),
        ]
    if "usd" in detail:
        cost = json.dumps({"total": float(detail["usd"])})
        attributes.append(attribute("langfuse.observation.cost_details", cost))
    for name in NOTES:
        if name in detail:
            value = redact_text(str(detail[name]))
            attributes.append(attribute(f"langfuse.observation.metadata.{name}", value))
    span = {
        "traceId": trace_id(org, ticket),
        "spanId": secrets.token_hex(8),
        "name": node,
        "kind": 1,
        "startTimeUnixNano": str(end_ns - int(seconds * 1e9)),
        "endTimeUnixNano": str(end_ns),
        "attributes": attributes,
    }
    resource = {"attributes": [attribute("service.name", "adlc")]}
    scope = {"scope": {"name": "adlc"}, "spans": [span]}
    return {"resourceSpans": [{"resource": resource, "scopeSpans": [scope]}]}


def make_client(
    host: str,
    public_key: str,
    secret_key: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=host,
        auth=(public_key, secret_key),
        timeout=5.0,  # a slow Langfuse must not slow the runs much
        transport=transport,
    )


@dataclass
class TracingRecorder:
    """A Recorder that also sends each finished step to Langfuse."""

    inner: Recorder
    client: httpx.AsyncClient
    org: str
    clock_ns: Callable[[], int] = time.time_ns

    async def event(self, ticket_key: str, node: str, detail: dict[str, Any]) -> None:
        await self.inner.event(ticket_key, node, detail)
        body = span_body(self.org, ticket_key, node, detail, self.clock_ns())
        try:
            response = await self.client.post(OTLP_PATH, json=body)
            response.raise_for_status()
        except httpx.HTTPError as error:
            print(f"trace not sent: {type(error).__name__}")

    async def start(self, ticket_key: str, title: str, repo: str, model: str) -> None:
        await self.inner.start(ticket_key, title, repo, model)

    async def approval(
        self, ticket_key: str, gate: Gate, decision: Decision, by: str, comment: str = ""
    ) -> bool:
        return await self.inner.approval(ticket_key, gate, decision, by, comment)

    async def artifact(self, ticket_key: str, kind: ArtifactKind, data: dict[str, Any]) -> str:
        return await self.inner.artifact(ticket_key, kind, data)

    async def load(self, artifact_id: str) -> dict[str, Any]:
        return await self.inner.load(artifact_id)

    async def events(self, ticket_key: str) -> list[tuple[str, dict[str, Any]]]:
        return await self.inner.events(ticket_key)

    async def find_active(self, signature: str, exclude_key: str) -> str | None:
        return await self.inner.find_active(signature, exclude_key)

    async def finish(self, ticket_key: str, outcome: str) -> None:
        await self.inner.finish(ticket_key, outcome)
