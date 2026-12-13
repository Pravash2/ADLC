"""Crash details from Sentry, read-only (internal-integration token: event:read, project:read).

One request: `GET /api/0/issues/<id>/events/latest/`. We copy out an allowlist of fields and
nothing else, so the user, the IP address, request bodies, cookies and headers can never reach
the evidence pack: they are not read at all.

Mobile apps ship minified JavaScript. If the release's source maps were not uploaded to Sentry,
every frame looks like `app:///index.android.bundle:1:23456`: useless for finding code. Then we
return `symbolicated=False` with no frames, and the evidence node asks a human to upload them.
"""

import re
from typing import Any

import httpx

from adlc.core.models import ErrorEvent, LogLine, StackFrame
from adlc.core.retry import RetryTransport
from adlc.ports import SourceError
from adlc.privacy.redact import redact_text

ISSUE_ID = re.compile(r"^\d+$")
ISSUE_LINK = re.compile(r"/issues/(\d+)")
MINIFIED = re.compile(r"\.(?:android\.)?(?:js)?bundle\b|main\.jsbundle|\.hbc\b")
MAX_BREADCRUMBS = 20


class SentryError(SourceError):
    pass


def make_client(
    base_url: str,
    token: str,
    timeout: float = 30.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=base_url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        timeout=timeout,
        transport=transport or RetryTransport(),
    )


def issue_id_from(text: str) -> str | None:
    """A Sentry issue id from a bare number or from a link like .../issues/4711/?query=x."""
    text = text.strip()
    if ISSUE_ID.match(text):
        return text
    found = ISSUE_LINK.search(text)
    return found.group(1) if found else None


def release_name(release: Any) -> str:
    """'com.app@1.4.2+45' -> '1.4.2' (the git tag is the version, without package or build)."""
    version = release.get("version") if isinstance(release, dict) else release
    if not isinstance(version, str):
        return ""
    return version.split("@")[-1].split("+")[0]


def entry(event: dict[str, Any], kind: str) -> dict[str, Any]:
    for item in event.get("entries") or []:
        if item.get("type") == kind:
            return dict(item.get("data") or {})
    return {}


def frame_from(raw: dict[str, Any]) -> StackFrame | None:
    file, line = raw.get("filename") or raw.get("absPath"), raw.get("lineNo")
    if not isinstance(file, str) or not isinstance(line, int) or line < 1:
        return None
    context = ""
    for number, text in raw.get("context") or []:
        if number == line:
            context = redact_text(str(text))[:300]
    return StackFrame(
        file=file, line=line, function=str(raw.get("function") or "?"), context=context
    )


def frames_from(event: dict[str, Any]) -> tuple[list[StackFrame], bool]:
    """(our in-app frames, symbolicated?). Minified-only frames mean not symbolicated."""
    values = entry(event, "exception").get("values") or []
    raw_frames: list[dict[str, Any]] = []
    for value in values:
        raw_frames += (value.get("stacktrace") or {}).get("frames") or []
    in_app = [f for f in raw_frames if f.get("inApp")]
    readable = [f for f in in_app if not MINIFIED.search(str(f.get("filename") or ""))]
    if in_app and not readable:
        return [], False  # we saw our own frames, but only as minified bundle positions
    frames = [x for x in map(frame_from, readable) if x is not None]
    return frames, True


def breadcrumbs_from(event: dict[str, Any]) -> list[LogLine]:
    lines: list[LogLine] = []
    for crumb in (entry(event, "breadcrumbs").get("values") or [])[-MAX_BREADCRUMBS:]:
        message = crumb.get("message") or crumb.get("category") or ""
        if not message or not isinstance(crumb.get("timestamp"), str):
            continue  # a crumb's `data` (urls, bodies) is never read
        lines.append(
            LogLine(
                ts=crumb["timestamp"],
                level=str(crumb.get("level") or "info"),
                message=redact_text(str(message))[:300],
            )
        )
    return lines


def tag(event: dict[str, Any], name: str) -> str:
    for item in event.get("tags") or []:
        if isinstance(item, dict) and item.get("key") == name:
            return str(item.get("value") or "")
    return ""


def event_from(issue_id: str, event: dict[str, Any]) -> ErrorEvent:
    frames, symbolicated = frames_from(event)
    return ErrorEvent(
        error_id=issue_id,
        title=redact_text(str(event.get("title") or "")),
        first_seen=str(event.get("dateCreated") or ""),
        release=release_name(event.get("release")),
        platform=str(event.get("platform") or ""),
        os=tag(event, "os"),
        device=tag(event, "device"),
        symbolicated=symbolicated,
        frames=frames,
        breadcrumbs=breadcrumbs_from(event),
    )


class SentryErrorSource:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def get(self, error_id: str) -> ErrorEvent | None:
        issue_id = issue_id_from(error_id)
        if issue_id is None:
            return None  # not a Sentry issue id or link: nothing to look up
        response = await self._client.get(f"/api/0/issues/{issue_id}/events/latest/")
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise SentryError(f"Sentry answered {response.status_code}")
        try:
            return event_from(issue_id, response.json())
        except (ValueError, TypeError, AttributeError) as exc:
            raise SentryError("Sentry sent an event we could not read") from exc
