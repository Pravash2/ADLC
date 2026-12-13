"""The signature of an error: two tickets with the same signature are about the same bug."""

from adlc.core.models import ErrorEvent
from adlc.evidence.select import in_app_frames


def error_signature(service: str, source_kind: str, event: ErrorEvent) -> str | None:
    """Sentry already groups events into issues, so its issue id is the signature. Without
    that (Elastic), use the exception type plus the top in-app frame (file and function, not
    the line: the line moves with every release). None when there is nothing to compare."""
    if source_kind == "sentry":
        return f"{service}:sentry:{event.error_id}"
    ours = in_app_frames(event.frames)
    if not ours:
        return None
    top = ours[-1]  # the last in-app frame is where it crashed
    kind = event.title.split(":", 1)[0].strip() or "error"
    return f"{service}:{kind}@{top.file}:{top.function}"
