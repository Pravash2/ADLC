from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest

from adlc.core.models import (
    CodeSnippet,
    Commit,
    ErrorEvent,
    EvidencePack,
    LogLine,
    StackFrame,
)
from adlc.evidence.builder import (
    MAX_FRAMES,
    build_evidence_pack,
    clean_pack,
    merge_commits,
    unique_files,
)
from adlc.evidence.git import GitError, GitHistory
from tests.gitrepo import make_repo

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
FIRST = "2026-12-08T09:58:00+00:00"
SHA = "a" * 40
EMAIL = "priya.sharma@" + "example.com"  # built in pieces, so no tool masks it


def frame(file: str = "src/answer.ts", line: int = 5, context: str = "") -> StackFrame:
    return StackFrame(file=file, line=line, function="lookup", context=context)


def event(frames: list[StackFrame] | None = None, **changes: object) -> ErrorEvent:
    base = {
        "error_id": "DEMO-1",
        "title": "KeyError in lookup",
        "first_seen": FIRST,
        "release": "1.4.2",
        "frames": frames if frames is not None else [frame()],
    }
    return ErrorEvent.model_validate(base | changes)


def commit(sha: str, message: str = "msg", files: list[str] | None = None) -> Commit:
    return Commit(
        sha=sha, date="2026-12-01T10:00:00+00:00", author="Dana", message=message, files=files or []
    )


@dataclass
class FakeHistory:
    """History in memory. Remembers every call, so tests can see what was asked."""

    logged: list[Commit] = field(default_factory=list)
    blamed: dict[tuple[str, int], Commit] = field(default_factory=dict)
    code_text: str = "some code"
    tag_list: list[str] = field(default_factory=lambda: ["v1.3", "v1.2"])
    fail: bool = False
    calls: list[tuple[str, ...]] = field(default_factory=list)
    since: datetime | None = None
    radius: int | None = None

    async def commits(self, sha: str, files: list[str], since: datetime) -> list[Commit]:
        self.calls.append(("commits", sha, *files))
        self.since = since
        if self.fail:
            raise GitError("git log failed: boom")
        return self.logged

    async def blame(self, sha: str, file: str, line: int) -> Commit | None:
        self.calls.append(("blame", sha, file, str(line)))
        return self.blamed.get((file, line))

    async def code(self, sha: str, file: str, line: int, radius: int) -> CodeSnippet | None:
        self.calls.append(("code", sha, file, str(line)))
        self.radius = radius
        return CodeSnippet(file=file, start=line, end=line, text=self.code_text)

    async def tags(self) -> list[str]:
        self.calls.append(("tags",))
        return self.tag_list


async def build(
    ev: ErrorEvent, history: FakeHistory, logs: list[LogLine] | None = None
) -> EvidencePack:
    return await build_evidence_pack(ev, logs or [], history, SHA, NOW)


# --- helpers ----------------------------------------------------------------------------


def test_each_file_once_in_the_order_first_seen() -> None:
    frames = [frame("b.ts"), frame("a.ts"), frame("b.ts", 9)]
    assert unique_files(frames) == ["b.ts", "a.ts"]


def test_merge_commits_keeps_each_sha_once_first_group_wins() -> None:
    first = commit("1" * 40, "from the log", ["a.ts"])
    again = commit("1" * 40, "from blame")
    other = commit("2" * 40)
    merged = merge_commits([first], [again, other])
    assert [c.sha for c in merged] == ["1" * 40, "2" * 40]
    assert merged[0].message == "from the log"


# --- clean_pack -------------------------------------------------------------------------


def dirty_pack() -> EvidencePack:
    text = f"mail {EMAIL} please"
    ev = event(
        [frame(context=text)],
        title=text,
        breadcrumbs=[LogLine(ts=FIRST, level="info", message=text, trace_id="t-1")],
    )
    return EvidencePack(
        base_sha=SHA,
        event=ev,
        logs=[LogLine(ts=FIRST, level="ERROR", message=text, trace_id="t-2", count=3)],
        commits=[commit("b" * 40, text, ["src/answer.ts"])],
        snippets=[CodeSnippet(file="src/answer.ts", start=3, end=7, text=f"const a = '{EMAIL}'")],
        deploy_tags=["v1.3"],
    )


def test_every_free_text_field_is_redacted() -> None:
    cleaned = clean_pack(dirty_pack())
    assert "example.com" not in cleaned.model_dump_json()
    assert "priya" not in cleaned.model_dump_json()
    assert "[REDACTED_EMAIL]" in cleaned.event.title
    assert "[REDACTED_EMAIL]" in cleaned.event.frames[0].context
    assert "[REDACTED_EMAIL]" in cleaned.event.breadcrumbs[0].message
    assert "[REDACTED_EMAIL]" in cleaned.logs[0].message
    assert "[REDACTED_EMAIL]" in cleaned.commits[0].message
    assert "[REDACTED_EMAIL]" in cleaned.snippets[0].text


def test_identifiers_are_left_exactly_as_they_are() -> None:
    # 16 digits in a row inside a sha: redaction would take it for a card number
    sha = "1234567890123456" + "abcdef" * 4
    pack = dirty_pack().model_copy(update={"base_sha": sha})
    pack = pack.model_copy(update={"commits": [commit(sha, "m", ["src/answer.ts"])]})
    cleaned = clean_pack(pack)
    assert cleaned.base_sha == sha
    assert cleaned.commits[0].sha == sha
    assert cleaned.commits[0].files == ["src/answer.ts"]
    assert cleaned.commits[0].date == "2026-12-01T10:00:00+00:00"
    assert cleaned.commits[0].author == "Dana"
    assert cleaned.event.error_id == "DEMO-1"
    assert cleaned.event.release == "1.4.2"
    assert cleaned.event.frames[0].file == "src/answer.ts"
    assert cleaned.logs[0].trace_id == "t-2"
    assert cleaned.logs[0].count == 3
    assert (cleaned.snippets[0].start, cleaned.snippets[0].end) == (3, 7)
    assert cleaned.deploy_tags == ["v1.3"]


def test_clean_pack_returns_a_copy_and_leaves_the_input_alone() -> None:
    pack = dirty_pack()
    cleaned = clean_pack(pack)
    assert cleaned is not pack
    assert EMAIL in pack.logs[0].message
    assert EMAIL in pack.snippets[0].text


def test_a_pack_with_nothing_to_hide_comes_back_equal() -> None:
    pack = EvidencePack(base_sha=SHA, event=event())
    assert clean_pack(pack) == pack


# --- build_evidence_pack: what goes in ------------------------------------------------------


async def test_only_in_app_frames_are_kept_and_only_their_files_are_asked_about() -> None:
    frames = [frame("node_modules/react/index.js", 7), frame("src/answer.ts", 5)]
    history = FakeHistory()
    pack = await build(event(frames), history)
    assert [f.file for f in pack.event.frames] == ["src/answer.ts"]
    assert ("commits", SHA, "src/answer.ts") in history.calls
    assert not any("node_modules" in part for call in history.calls for part in call)


async def test_everything_is_read_at_the_pinned_sha_and_the_pack_records_it() -> None:
    history = FakeHistory()
    pack = await build(event(), history)
    assert pack.base_sha == SHA
    assert all(call[1] == SHA for call in history.calls if call[0] != "tags")


async def test_the_history_window_is_14_days_back_and_the_code_window_is_40_lines() -> None:
    history = FakeHistory()
    await build(event(), history)
    assert history.since == datetime(2026, 11, 24, 10, 0, tzinfo=UTC)
    assert history.radius == 40


async def test_the_windows_can_be_changed() -> None:
    history = FakeHistory()
    await build_evidence_pack(event(), [], history, SHA, NOW, days=3, radius=5)
    assert history.since == datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    assert history.radius == 5


async def test_logs_outside_the_window_are_gone_and_the_rest_are_deduped() -> None:
    logs = [
        LogLine(ts="2026-12-08T06:00:00+00:00", level="ERROR", message="too early"),
        LogLine(ts="2026-12-08T09:50:00+00:00", level="ERROR", message="miss for user 1"),
        LogLine(ts="2026-12-08T09:51:00+00:00", level="ERROR", message="miss for user 2"),
    ]
    pack = await build(event(), FakeHistory(), logs)
    assert [(x.message, x.count) for x in pack.logs] == [("miss for user 1", 2)]


async def test_log_commits_come_first_then_blamed_commits_each_sha_once() -> None:
    in_log = commit("1" * 40, "in the log", ["src/answer.ts"])
    older = commit("2" * 40, "months ago")
    history = FakeHistory(
        logged=[in_log],
        blamed={("src/answer.ts", 5): in_log, ("src/other.ts", 3): older},
    )
    pack = await build(event([frame(), frame("src/other.ts", 3)]), history)
    assert [c.sha for c in pack.commits] == ["1" * 40, "2" * 40]
    assert pack.commits[0].message == "in the log"


async def test_one_snippet_per_frame_and_the_same_place_is_not_repeated() -> None:
    history = FakeHistory()
    pack = await build(event([frame(line=5), frame(line=5), frame(line=9)]), history)
    assert [(s.file, s.start) for s in pack.snippets] == [
        ("src/answer.ts", 5),
        ("src/answer.ts", 9),
    ]
    assert [c for c in history.calls if c[0] == "blame"] == [
        ("blame", SHA, "src/answer.ts", "5"),
        ("blame", SHA, "src/answer.ts", "9"),
    ]


async def test_never_more_than_max_frames_are_followed_up() -> None:
    frames = [frame(line=n) for n in range(1, 31)]
    history = FakeHistory()
    pack = await build(event(frames), history)
    assert len(pack.event.frames) == MAX_FRAMES
    assert len([c for c in history.calls if c[0] == "code"]) == MAX_FRAMES


async def test_the_deploy_tags_are_in_the_pack() -> None:
    pack = await build(event(), FakeHistory(tag_list=["v1.3", "v1.2", "v1.1"]))
    assert pack.deploy_tags == ["v1.3", "v1.2", "v1.1"]


# --- build_evidence_pack: nothing to go on ---------------------------------------------------


async def test_no_in_app_frames_means_no_git_calls_at_all() -> None:
    history = FakeHistory()
    pack = await build(event([frame("node_modules/x.js")]), history)
    assert history.calls == []
    assert pack.commits == [] and pack.snippets == [] and pack.deploy_tags == []
    assert pack.base_sha == SHA


async def test_no_frames_and_no_logs_is_empty_so_the_run_asks_for_more() -> None:
    assert (await build(event([]), FakeHistory())).is_empty


async def test_logs_alone_are_enough_to_go_on() -> None:
    logs = [LogLine(ts="2026-12-08T09:55:00+00:00", level="ERROR", message="boom")]
    pack = await build(event([]), FakeHistory(), logs)
    assert not pack.is_empty


async def test_a_blame_or_a_snippet_that_is_missing_is_skipped_not_a_crash() -> None:
    pack = await build(event(), FakeHistory())  # nothing blamed
    assert pack.commits == []
    assert len(pack.snippets) == 1


async def test_a_git_failure_is_not_hidden() -> None:
    with pytest.raises(GitError, match="boom"):
        await build(event(), FakeHistory(fail=True))


# --- build_evidence_pack: redaction end to end -------------------------------------------------


async def test_nothing_personal_reaches_the_pack() -> None:
    text = f"reported by {EMAIL}"
    history = FakeHistory(
        logged=[commit("1" * 40, text, ["src/answer.ts"])], code_text=f"// owner: {EMAIL}"
    )
    logs = [LogLine(ts=FIRST, level="ERROR", message=text)]
    pack = await build(event(title=text), history, logs)
    dumped = pack.model_dump_json()
    assert "example.com" not in dumped
    assert "priya" not in dumped
    assert pack.base_sha == SHA


# --- the real thing: a real repo through GitHistory ---------------------------------------------


async def test_a_real_repo_gives_the_commits_the_blame_and_the_code(tmp_path: Path) -> None:
    r, sha = make_repo(tmp_path)
    ev = event([frame("node_modules/react/index.js", 7), frame("src/answer.ts", 5)])
    pack = await build_evidence_pack(ev, [], GitHistory(r), sha["c5"], NOW)
    assert pack.base_sha == sha["c5"]
    assert [c.sha for c in pack.commits] == [sha["c5"], sha["c4"], sha["c3"]]  # last 14 days
    assert pack.snippets[0].text.splitlines()[4] == "line 5 fixed"
    assert pack.snippets[0].start == 1
    assert pack.deploy_tags == ["v1.3", "v1.2", "v1.1"]


async def test_a_real_repo_pinned_to_an_older_commit_does_not_see_later_ones(
    tmp_path: Path,
) -> None:
    r, sha = make_repo(tmp_path)
    pack = await build_evidence_pack(event(), [], GitHistory(r), sha["c4"], NOW)
    assert [c.sha for c in pack.commits] == [sha["c4"], sha["c3"]]
    assert "two" not in pack.snippets[0].text  # the c5 change is not in the code we read


async def test_a_blamed_commit_older_than_14_days_is_still_included(tmp_path: Path) -> None:
    r, sha = make_repo(tmp_path)
    pack = await build_evidence_pack(event([frame(line=1)]), [], GitHistory(r), sha["c5"], NOW)
    assert sha["c1"] in [c.sha for c in pack.commits]  # line 1 was last changed on 1 Oct
