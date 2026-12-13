import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from adlc.adapters.errors.sentry import (
    SentryError,
    SentryErrorSource,
    issue_id_from,
    make_client,
    release_name,
)
from adlc.ports import SourceError

RECORDED = Path(__file__).resolve().parents[2] / "fixtures/recorded"
OK = json.loads((RECORDED / "sentry_event.json").read_text())
MINIFIED = json.loads((RECORDED / "sentry_event_minified.json").read_text())
EMAIL = "priya.sharma@" + "example.com"


def source(
    reply: dict[str, Any] | httpx.Response | None = None,
) -> tuple[SentryErrorSource, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=reply if reply is not None else OK)

    client = make_client(
        "https://sentry.example.com", "TOK", transport=httpx.MockTransport(handler)
    )
    return SentryErrorSource(client), seen


# --- finding the issue -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("4711", "4711"),
        (" 4711\n", "4711"),
        ("https://sentry.io/organizations/trinet/issues/4711/?project=2", "4711"),
        ("https://trinet.sentry.io/issues/4711/events/abc/", "4711"),
        ("DEMO-1", None),
        ("", None),
        ("https://example.com/other/4711", None),
        ("4711; DROP", None),
    ],
)
def test_the_issue_id_comes_from_a_number_or_a_link(text: str, expected: str | None) -> None:
    assert issue_id_from(text) == expected


@pytest.mark.parametrize(
    ("release", "expected"),
    [
        ({"version": "com.trinet.app@1.4.2+45"}, "1.4.2"),
        ({"version": "1.4.2"}, "1.4.2"),
        ("app@2.0.0", "2.0.0"),
        (None, ""),
        ({"version": 5}, ""),
    ],
)
def test_the_release_is_the_plain_version(release: Any, expected: str) -> None:
    assert release_name(release) == expected


# --- what we ask ----------------------------------------------------------------------------------


async def test_one_read_with_the_bearer_token_and_the_issue_id_in_the_path() -> None:
    src, seen = source()
    await src.get("https://sentry.io/organizations/trinet/issues/4711/?x=1")
    [request] = seen
    assert (request.method, request.url.path) == ("GET", "/api/0/issues/4711/events/latest/")
    assert request.headers["Authorization"] == "Bearer TOK"


async def test_something_that_is_not_an_issue_id_makes_no_request() -> None:
    src, seen = source()
    assert await src.get("../../organizations") is None
    assert seen == []


# --- what we keep --------------------------------------------------------------------------------


async def test_the_event_has_release_platform_os_device_and_only_our_frames() -> None:
    src, _ = source()
    event = await src.get("4711")
    assert event is not None
    assert (event.error_id, event.release, event.platform) == ("4711", "1.4.2", "javascript")
    assert (event.os, event.device, event.symbolicated) == ("Android 14", "Pixel 8", True)
    assert event.first_seen == "2026-12-08T09:58:00Z"
    # library frame dropped, the frame with line 0 dropped, order kept (the crash is last)
    assert [(f.file, f.line, f.function) for f in event.frames] == [
        ("src/other.ts", 1, "handler"),
        ("src/answer.ts", 5, "lookup"),
    ]
    assert event.frames[1].context == "return table[id].text"


async def test_no_user_ip_request_body_cookie_or_header_reaches_the_event() -> None:
    src, _ = source()
    event = await src.get("4711")
    assert event is not None
    text = event.model_dump_json()
    for secret in ["203.0.113.7", "hunter2", "secret", "Bearer zzz", "token=abc123", "id:77"]:
        assert secret not in text
    assert EMAIL not in text


async def test_only_the_last_twenty_breadcrumbs_are_kept_and_they_are_redacted() -> None:
    src, _ = source()
    event = await src.get("4711")
    assert event is not None
    crumbs = event.breadcrumbs
    assert len(crumbs) == 20
    assert crumbs[-1].message == "tapped Send by [REDACTED_EMAIL]"
    assert all(c.message for c in crumbs)  # a crumb with no message falls back to its category
    assert crumbs[0].message == "screen 6"  # 26 crumbs in the event: only the last 20 are kept


async def test_minified_frames_mean_not_symbolicated_and_no_frames() -> None:
    src, _ = source(MINIFIED)
    event = await src.get("4711")
    assert event is not None
    assert event.symbolicated is False
    assert event.frames == []
    assert event.release == "1.4.2"


async def test_an_event_without_any_in_app_frame_is_still_symbolicated_but_empty() -> None:
    plain = json.loads(json.dumps(OK))
    for f in plain["entries"][0]["data"]["values"][0]["stacktrace"]["frames"]:
        f["inApp"] = False
    src, _ = source(plain)
    event = await src.get("4711")
    assert event is not None and event.symbolicated is True and event.frames == []


# --- failures -------------------------------------------------------------------------------------


async def test_not_found_is_none() -> None:
    src, _ = source(httpx.Response(404, json={"detail": "not found"}))
    assert await src.get("4711") is None


@pytest.mark.parametrize("status", [401, 403, 429, 500])
async def test_other_statuses_are_source_errors(status: int) -> None:
    src, _ = source(httpx.Response(status, json={}))
    with pytest.raises(SentryError) as caught:
        await src.get("4711")
    assert isinstance(caught.value, SourceError) and str(status) in str(caught.value)


@pytest.mark.parametrize("body", ["<html>", "[]", '"text"', "null"])
async def test_an_answer_of_the_wrong_shape_is_a_source_error(body: str) -> None:
    src, _ = source(httpx.Response(200, text=body))
    with pytest.raises(SentryError):
        await src.get("4711")


async def test_the_source_line_of_a_frame_is_redacted_too() -> None:
    leaky = json.loads(json.dumps(OK))
    frames = leaky["entries"][0]["data"]["values"][0]["stacktrace"]["frames"]
    frames[2]["context"][1][1] = f'const to = "{EMAIL}"'
    src, _ = source(leaky)
    event = await src.get("4711")
    assert event is not None
    assert EMAIL not in event.frames[1].context
    assert "[REDACTED_EMAIL]" in event.frames[1].context
