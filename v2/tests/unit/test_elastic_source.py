import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from adlc.adapters.errors.fixture import FixtureErrorSource
from adlc.adapters.logs.elastic import ElasticError, ElasticLogSource, build_query, make_client
from adlc.core.models import ErrorEvent
from adlc.ports import SourceError

RECORDED = json.loads(
    (Path(__file__).resolve().parents[2] / "fixtures/recorded/elastic_search.json").read_text()
)
EVENT = ErrorEvent(error_id="DEMO-1", title="KeyError", first_seen="2026-12-08T09:58:00+00:00")
EMAIL = "priya.sharma@" + "example.com"


def source(
    reply: dict[str, Any] | httpx.Response | None = None,
) -> tuple[ElasticLogSource, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=reply if reply is not None else RECORDED)

    client = make_client("https://es.example.com", "KEY123", transport=httpx.MockTransport(handler))
    return ElasticLogSource(client, "trinet-assistant-logs-*"), seen


async def test_the_only_request_is_a_search_with_the_read_only_key() -> None:
    src, seen = source()
    await src.logs_for(EVENT)
    [request] = seen
    assert (request.method, request.url.path) == ("POST", "/trinet-assistant-logs-*/_search")
    assert request.headers["Authorization"] == "ApiKey KEY123"


async def test_the_query_has_the_window_the_ids_and_an_allowlist_of_fields() -> None:
    body = build_query(EVENT, 15)
    assert body is not None
    assert body["_source"] == ["@timestamp", "message", "log.level", "trace.id"]
    bool_ = body["query"]["bool"]
    assert bool_["filter"][0]["range"]["@timestamp"] == {
        "gte": "2026-12-08T09:43:00+00:00",
        "lte": "2026-12-08T10:13:00+00:00",
    }
    assert {"term": {"error.id": "DEMO-1"}} in bool_["should"]
    assert {"term": {"trace.id": "DEMO-1"}} in bool_["should"]
    assert bool_["minimum_should_match"] == 1


async def test_the_error_id_is_data_in_the_json_body_never_part_of_the_url() -> None:
    src, seen = source()
    evil = EVENT.model_copy(update={"error_id": '"}}, "x": {"match_all": {}'})
    await src.logs_for(evil)
    assert seen[0].url.path == "/trinet-assistant-logs-*/_search"
    assert json.loads(seen[0].content)["query"]["bool"]["should"][0]["term"]["error.id"] == (
        evil.error_id
    )


async def test_lines_are_read_flat_or_nested_unreadable_hits_are_skipped() -> None:
    src, _ = source()
    lines = await src.logs_for(EVENT)
    # nested "log.level" and flat "log.level" both read; the hits without a message are gone
    assert [(x.level, x.message) for x in lines] == [
        ("WARN", "cache miss for user 17"),
        ("ERROR", "lookup failed for q-42, user [REDACTED_EMAIL]"),
    ]
    assert not any("unrelated failure" in x.message for x in lines)  # hours earlier


async def test_similar_lines_are_merged_with_a_count() -> None:
    src, _ = source()
    lines = await src.logs_for(EVENT)
    warn = [x for x in lines if x.level == "WARN"]
    assert [x.count for x in warn] == [2]


async def test_the_message_is_redacted_and_conversation_fields_never_arrive() -> None:
    src, _ = source()
    lines = await src.logs_for(EVENT)
    text = json.dumps([x.model_dump() for x in lines])
    assert "example.com" not in text
    assert "[REDACTED_EMAIL]" in text
    assert "123-45-6789" not in text  # the conversation text in the recorded hit
    assert "conversation" not in text
    assert [x.trace_id for x in lines if x.level == "ERROR"] == ["t-9"]


async def test_at_most_fifty_lines_are_kept() -> None:
    many = {
        "hits": {
            "hits": [
                {
                    "_source": {
                        "@timestamp": f"2026-12-08T09:58:{i % 60:02d}.000Z",
                        "message": f"distinct-{'x' * i}",
                    }
                }
                for i in range(120)
            ]
        }
    }
    src, _ = source(many)
    assert len(await src.logs_for(EVENT)) == 50


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503])
async def test_an_error_status_is_a_source_error(status: int) -> None:
    src, _ = source(httpx.Response(status, json={"error": "no"}))
    with pytest.raises(ElasticError) as caught:
        await src.logs_for(EVENT)
    assert isinstance(caught.value, SourceError)
    assert str(status) in str(caught.value)


async def test_an_answer_that_is_not_json_is_a_source_error() -> None:
    src, _ = source(httpx.Response(200, text="<html>proxy login</html>"))
    with pytest.raises(ElasticError):
        await src.logs_for(EVENT)


async def test_no_usable_time_means_no_request_and_no_lines() -> None:
    src, seen = source()
    assert await src.logs_for(EVENT.model_copy(update={"first_seen": "garbage"})) == []
    assert seen == []


@pytest.mark.parametrize("index", ["../_all", "a/b", "a?b", "A B", "", "-x"])
def test_an_index_that_could_change_the_url_is_refused(index: str) -> None:
    with pytest.raises(ValueError, match="index"):
        ElasticLogSource(make_client("https://es", "k"), index)


async def test_it_gives_the_same_kind_of_answer_as_the_fixture_source() -> None:
    from adlc.adapters.logs.fixture import FixtureLogSource

    scenario = Path(__file__).resolve().parents[2] / "fixtures/scenarios/coverage-keyerror"
    event = await FixtureErrorSource(scenario).get("DEMO-1")
    assert event is not None
    src, _ = source()
    elastic = await src.logs_for(event)
    fixture = await FixtureLogSource(scenario).logs_for(event)
    assert {type(x) for x in elastic} == {type(x) for x in fixture}
    assert [x.level for x in elastic if x.level == "ERROR"] == ["ERROR"]
