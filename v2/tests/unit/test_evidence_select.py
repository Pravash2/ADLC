from adlc.core.models import LogLine, StackFrame
from adlc.evidence.select import in_app_frames, parse_ts, select_logs, shape

FIRST = "2026-12-08T10:00:00+00:00"


def frame(file: str, line: int = 10) -> StackFrame:
    return StackFrame(file=file, line=line, function="f")


def log(ts: str, message: str = "boom", level: str = "ERROR", count: int = 1) -> LogLine:
    return LogLine(ts=ts, level=level, message=message, count=count)


# --- in_app_frames ---------------------------------------------------------


def test_our_own_frames_are_kept_in_order() -> None:
    frames = [frame("src/answer.ts"), frame("src/lookup.ts", 4)]
    assert in_app_frames(frames) == frames


def test_library_and_system_frames_are_dropped() -> None:
    frames = [
        frame("node_modules/react/index.js"),
        frame("src/answer.ts"),
        frame("[native code]"),
        frame("<anonymous>"),
        frame("node:internal/process/task_queues"),
        frame("/usr/lib/python3.12/site-packages/httpx/_client.py"),
    ]
    assert [f.file for f in in_app_frames(frames)] == ["src/answer.ts"]


def test_a_file_that_only_looks_like_a_marker_is_kept() -> None:
    assert in_app_frames([frame("src/node_utils.ts")]) != []


def test_no_frames_gives_no_frames() -> None:
    assert in_app_frames([]) == []


# --- select_logs: the window -------------------------------------------------


def test_lines_far_from_the_first_sighting_are_dropped_before_and_after() -> None:
    logs = [
        log("2026-12-08T09:30:00+00:00", "too early"),
        log("2026-12-08T09:50:00+00:00", "near before"),
        log("2026-12-08T10:10:00+00:00", "near after"),
        log("2026-12-08T10:40:00+00:00", "too late"),
    ]
    assert [x.message for x in select_logs(logs, FIRST)] == ["near before", "near after"]


def test_a_line_exactly_at_the_edge_is_kept() -> None:
    edge = [log("2026-12-08T09:45:00+00:00"), log("2026-12-08T10:15:00+00:00", "after")]
    assert len(select_logs(edge, FIRST)) == 2


def test_the_window_can_be_changed() -> None:
    logs = [log("2026-12-08T09:50:00+00:00")]
    assert select_logs(logs, FIRST, minutes=5) == []
    assert len(select_logs(logs, FIRST, minutes=15)) == 1


def test_a_line_with_a_bad_timestamp_is_dropped_not_a_crash() -> None:
    assert select_logs([log("yesterday-ish")], FIRST) == []


def test_a_bad_first_sighting_gives_no_logs() -> None:
    assert select_logs([log("2026-12-08T10:00:00+00:00")], "unknown") == []


def test_a_time_without_a_timezone_counts_as_utc() -> None:
    assert len(select_logs([log("2026-12-08T10:01:00")], FIRST)) == 1
    assert parse_ts("2026-12-08T10:01:00") == parse_ts("2026-12-08T10:01:00+00:00")


def test_a_timezone_other_than_utc_is_converted() -> None:
    # 15:31 in +05:30 is 10:01 UTC
    assert len(select_logs([log("2026-12-08T15:31:00+05:30")], FIRST)) == 1


# --- select_logs: dedupe -------------------------------------------------------


def test_lines_that_differ_only_by_numbers_become_one_line_with_a_count() -> None:
    logs = [
        log("2026-12-08T09:52:00+00:00", "cache miss for user 902"),
        log("2026-12-08T09:50:00+00:00", "cache miss for user 17"),
        log("2026-12-08T09:55:00+00:00", "cache miss for user 5"),
    ]
    [only] = select_logs(logs, FIRST)
    assert only.count == 3
    assert only.message == "cache miss for user 17"  # the earliest one is kept


def test_the_same_message_at_a_different_level_is_not_merged() -> None:
    logs = [
        log("2026-12-08T09:50:00+00:00", "retry 1", level="WARN"),
        log("2026-12-08T09:51:00+00:00", "retry 2", level="ERROR"),
    ]
    assert len(select_logs(logs, FIRST)) == 2


def test_the_input_is_not_changed() -> None:
    logs = [log("2026-12-08T09:50:00+00:00", "a 1"), log("2026-12-08T09:51:00+00:00", "a 2")]
    select_logs(logs, FIRST)
    assert [x.count for x in logs] == [1, 1]
    assert len(logs) == 2


# --- select_logs: ranking and the limit --------------------------------------


def test_the_result_is_in_time_order() -> None:
    logs = [
        log("2026-12-08T10:05:00+00:00", "later"),
        log("2026-12-08T09:55:00+00:00", "earlier"),
    ]
    assert [x.message for x in select_logs(logs, FIRST)] == ["earlier", "later"]


def test_errors_beat_info_when_there_is_a_limit() -> None:
    logs = [
        log("2026-12-08T09:50:00+00:00", "just info", level="INFO"),
        log("2026-12-08T09:51:00+00:00", "a warning", level="WARN"),
        log("2026-12-08T09:52:00+00:00", "the error", level="ERROR"),
    ]
    assert [x.message for x in select_logs(logs, FIRST, limit=2)] == ["a warning", "the error"]


def test_a_more_frequent_line_beats_a_rarer_one_of_the_same_level() -> None:
    logs = [
        log("2026-12-08T09:50:00+00:00", "rare"),
        log("2026-12-08T09:51:00+00:00", "common 1"),
        log("2026-12-08T09:52:00+00:00", "common 2"),
    ]
    assert [x.message for x in select_logs(logs, FIRST, limit=1)] == ["common 1"]


def test_never_more_than_the_limit() -> None:
    logs = [
        log(f"2026-12-08T09:5{i % 10}:00+00:00", f"distinct message {'x' * i}") for i in range(60)
    ]
    assert len(select_logs(logs, FIRST)) == 50
    assert len(select_logs(logs, FIRST, limit=7)) == 7


def test_level_names_are_not_case_sensitive_for_ranking() -> None:
    logs = [
        log("2026-12-08T09:50:00+00:00", "info", level="info"),
        log("2026-12-08T09:51:00+00:00", "err", level="error"),
    ]
    assert [x.message for x in select_logs(logs, FIRST, limit=1)] == ["err"]


def test_shape_replaces_every_number() -> None:
    assert shape("user 17 saw 3 errors at 10:05") == "user # saw # errors at #:#"
