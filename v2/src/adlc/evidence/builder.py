"""Put the evidence pack together: the crash, the logs, the history and the code around it.

Plain code, no model. Sources are passed in (a History for git, plain lists for the error
event and the logs), so tests need no repo and no network.
"""

from datetime import datetime, timedelta
from typing import Protocol

from adlc.core.models import (
    CodeSnippet,
    Commit,
    ErrorEvent,
    EvidencePack,
    LogLine,
    StackFrame,
    Ticket,
)
from adlc.evidence.select import in_app_frames, select_logs
from adlc.privacy.redact import redact_text

MAX_FRAMES = 10  # a deep stack trace must not mean a hundred git calls
MAX_REPORT = 4000  # characters of a person's bug report


class History(Protocol):
    """What the builder needs from git. The real one is GitHistory; tests use a fake."""

    async def commits(self, sha: str, files: list[str], since: datetime) -> list[Commit]: ...

    async def blame(self, sha: str, file: str, line: int) -> Commit | None: ...

    async def code(self, sha: str, file: str, line: int, radius: int) -> CodeSnippet | None: ...

    async def tags(self) -> list[str]: ...


def unique_files(frames: list[StackFrame]) -> list[str]:
    """The file of each frame, each file once, in the order first seen."""
    return list(dict.fromkeys(f.file for f in frames))


def merge_commits(*groups: list[Commit]) -> list[Commit]:
    """All commits, each sha once. The first group to mention a sha wins, order is kept."""
    seen: dict[str, Commit] = {}
    for group in groups:
        for commit in group:
            seen.setdefault(commit.sha, commit)
    return list(seen.values())


def clean_pack(pack: EvidencePack) -> EvidencePack:
    """A copy of the pack with personal data and secrets removed from every FREE TEXT field.

    Only text that people or programs wrote is redacted: the error title, a frame's source
    context, breadcrumb and log messages, commit messages, and the code itself. Identifiers
    (shas, file names, dates, ids, tags) are left alone, because redaction can damage them:
    about 1 random 40-character sha in 600 contains a run of 16 digits that looks like a
    card number, and a damaged sha breaks every git call after it.
    """
    event = pack.event.model_copy(
        update={
            "title": redact_text(pack.event.title),
            "frames": [
                f.model_copy(update={"context": redact_text(f.context)}) for f in pack.event.frames
            ],
            "breadcrumbs": [
                b.model_copy(update={"message": redact_text(b.message)})
                for b in pack.event.breadcrumbs
            ],
        }
    )
    return pack.model_copy(
        update={
            "event": event,
            "logs": [x.model_copy(update={"message": redact_text(x.message)}) for x in pack.logs],
            "commits": [
                c.model_copy(update={"message": redact_text(c.message)}) for c in pack.commits
            ],
            "snippets": [s.model_copy(update={"text": redact_text(s.text)}) for s in pack.snippets],
        }
    )


async def build_evidence_pack(
    event: ErrorEvent,
    logs: list[LogLine],
    history: History,
    base_sha: str,
    now: datetime,
    days: int = 14,
    radius: int = 40,
) -> EvidencePack:
    """Gather the evidence for one crash, all read at the one commit `base_sha`.

    A git failure is not caught here: the caller decides what a broken repo means.
    """
    frames = in_app_frames(event.frames)[:MAX_FRAMES]
    chosen = select_logs(logs, event.first_seen)
    commits: list[Commit] = []
    snippets: list[CodeSnippet] = []
    tags: list[str] = []
    if frames:
        since = now - timedelta(days=days)
        logged = await history.commits(base_sha, unique_files(frames), since)
        blamed: list[Commit] = []
        seen: set[tuple[str, int]] = set()
        for frame in frames:
            if (frame.file, frame.line) in seen:
                continue
            seen.add((frame.file, frame.line))
            if (blame := await history.blame(base_sha, frame.file, frame.line)) is not None:
                blamed.append(blame)
            snippet = await history.code(base_sha, frame.file, frame.line, radius)
            if snippet is not None:
                snippets.append(snippet)
        commits = merge_commits(logged, blamed)
        tags = await history.tags()
    pack = EvidencePack(
        base_sha=base_sha,
        event=event.model_copy(update={"frames": frames}),
        logs=chosen,
        commits=commits,
        snippets=snippets,
        deploy_tags=tags,
    )
    return clean_pack(pack)


def report_pack(ticket: Ticket, base_sha: str, now: datetime) -> EvidencePack:
    """The evidence for a bug a person saw: no crash, so only their words and the code."""
    event = ErrorEvent(
        error_id=ticket.key, title=redact_text(ticket.summary), first_seen=now.isoformat()
    )
    words = redact_text(f"{ticket.summary}\n\n{ticket.description}")  # redact BEFORE cutting
    return EvidencePack(base_sha=base_sha, event=event, report=words[:MAX_REPORT])
