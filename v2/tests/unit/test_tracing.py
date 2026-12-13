import json
from typing import Any

import httpx

from adlc.fakes import MemoryRecorder
from adlc.ops.tracing import TracingRecorder, make_client, span_body, trace_id

CALL = {
    "seconds": 2.0,
    "model": "claude-sonnet-5-5",
    "input_tokens": 10,
    "output_tokens": 5,
    "usd": "0.12",
    "attempt_result": {"note": "SECRET CODE"},
}


def attributes(body: dict[str, Any]) -> dict[str, str]:
    span = body["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    return {a["key"]: a["value"]["stringValue"] for a in span["attributes"]}


def test_a_span_has_tokens_and_cost_and_no_text() -> None:
    body = span_body("o", "BUG-1", "root_cause", CALL, 5_000_000_000)
    found = attributes(body)
    assert json.loads(found["langfuse.observation.usage_details"]) == {"input": 10, "output": 5}
    assert json.loads(found["langfuse.observation.cost_details"]) == {"total": 0.12}
    span = body["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    assert span["startTimeUnixNano"] == "3000000000" and span["traceId"] == trace_id("o", "BUG-1")
    assert "SECRET" not in json.dumps(body)


async def test_each_event_is_sent_and_a_failure_is_harmless() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(500 if len(seen) > 1 else 200)

    inner = MemoryRecorder()
    await inner.start("BUG-1", "t", "r", "m")
    client = make_client("http://lf", "pk", "sk", httpx.MockTransport(handle))
    recorder = TracingRecorder(inner, client, "org")
    await recorder.event("BUG-1", "claim", {"seconds": 0.1})
    await recorder.event("BUG-1", "triage", CALL)
    assert [node for node, _ in await recorder.events("BUG-1")] == ["claim", "triage"]
    assert len(seen) == 2 and seen[0].url.path == "/api/public/otel/v1/traces"
    assert seen[0].headers["authorization"].startswith("Basic ")


def test_the_trace_link_points_at_the_same_trace_the_spans_go_to() -> None:
    from adlc.ops.tracing import span_body, trace_id, trace_url

    link = trace_url("http://localhost:3100/", "adlc", "org-1", "SCRUM-99")
    assert link == f"http://localhost:3100/project/adlc/traces/{trace_id('org-1', 'SCRUM-99')}"
    body = span_body("org-1", "SCRUM-99", "triage", {"seconds": 1}, 10**18)
    assert link.endswith(body["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["traceId"])
