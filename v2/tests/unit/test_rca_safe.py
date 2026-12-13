import pytest

from adlc.rca.safe import MAX_HITS, MAX_LINE_CHARS, MAX_LINES, parse_grep, safe_path, window_lines

SHA = "a" * 40


# --- safe_path --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("src/a.ts", "src/a.ts"),
        ("./src/a.ts", "src/a.ts"),
        ("src//a.ts", "src/a.ts"),
        ("a..b.ts", "a..b.ts"),
        ("src/..hidden", "src/..hidden"),
        ("dir with space/f.ts", "dir with space/f.ts"),
        ("src/", "src"),
    ],
)
def test_a_plain_repo_relative_path_is_accepted_and_tidied(given: str, expected: str) -> None:
    assert safe_path(given) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "/etc/passwd",
        "../secret",
        "src/../../secret",
        "src/..",
        "..",
        "-rf",
        "--output=x",
        ":(top)x",
        ":/x",
        "a\x00b",
        "a\nb",
        "a\\b",
        ".",
    ],
)
def test_a_path_that_could_leave_the_repo_or_act_as_an_option_is_refused(bad: str) -> None:
    with pytest.raises(ValueError):
        safe_path(bad)


# --- parse_grep -------------------------------------------------------------------------------


def grep_line(path: str, line: int, text: str) -> str:
    return f"{SHA}:{path}:{line}:{text}"


def test_a_match_loses_the_sha_prefix_and_gets_a_space_after_the_line_number() -> None:
    hits, total = parse_grep(grep_line("src/a.ts", 5, "  return table[id].text"), SHA)
    assert hits == ["src/a.ts:5: return table[id].text"]
    assert total == 1


def test_a_colon_inside_the_text_stays_in_the_text() -> None:
    hits, _ = parse_grep(grep_line("a.py", 3, "x = {'k': 1}  # note: here"), SHA)
    assert hits == ["a.py:3: x = {'k': 1}  # note: here"]


def test_lines_that_are_not_matches_are_skipped_and_not_counted() -> None:
    out = "\n".join(
        [
            grep_line("a.ts", 1, "one"),
            "--",
            "Binary file x.png matches",
            "",
            f"{SHA}:b.ts:notanumber:text",
            "garbage without the prefix",
            f"{'b' * 40}:c.ts:1:other sha",
            grep_line("c.ts", 2, "two"),
        ]
    )
    hits, total = parse_grep(out, SHA)
    assert hits == ["a.ts:1: one", "c.ts:2: two"]
    assert total == 2


def test_only_the_first_fifty_hits_are_kept_but_all_are_counted() -> None:
    out = "\n".join(grep_line("a.ts", n, f"hit {n}") for n in range(1, 121))
    hits, total = parse_grep(out, SHA)
    assert len(hits) == MAX_HITS == 50
    assert hits[0] == "a.ts:1: hit 1" and hits[-1] == "a.ts:50: hit 50"
    assert total == 120


def test_a_custom_limit_is_used() -> None:
    out = "\n".join(grep_line("a.ts", n, "x") for n in range(1, 6))
    assert len(parse_grep(out, SHA, limit=2)[0]) == 2


def test_a_very_long_line_is_cut() -> None:
    hits, _ = parse_grep(grep_line("min.js", 1, "x" * 5000), SHA)
    assert hits[0] == "min.js:1: " + "x" * MAX_LINE_CHARS


def test_no_output_means_no_hits() -> None:
    assert parse_grep("", SHA) == ([], 0)


# --- window_lines -----------------------------------------------------------------------------

TEXT = "".join(f"line {n}\n" for n in range(1, 11))


def test_lines_are_numbered_from_one() -> None:
    assert window_lines("a\nb\n") == "1: a\n2: b"


def test_a_final_newline_makes_no_extra_line_and_a_missing_one_is_fine() -> None:
    assert window_lines("a\nb") == window_lines("a\nb\n") == "1: a\n2: b"


def test_a_blank_line_in_the_middle_is_kept() -> None:
    assert window_lines("a\n\nc\n") == "1: a\n2: \n3: c"


def test_windows_line_endings_are_cleaned() -> None:
    assert window_lines("a\r\nb\r\n") == "1: a\n2: b"


def test_start_and_limit_pick_a_window_and_say_what_is_left() -> None:
    out = window_lines(TEXT, start=3, limit=2)
    assert out == "3: line 3\n4: line 4\n... 6 more lines, call again with start=5"


def test_the_last_window_has_no_footer() -> None:
    assert window_lines(TEXT, start=9, limit=5) == "9: line 9\n10: line 10"


def test_a_start_below_one_is_one() -> None:
    assert window_lines(TEXT, start=-4, limit=1).startswith("1: line 1\n")
    assert window_lines(TEXT, start=0, limit=1).startswith("1: line 1\n")


def test_a_start_past_the_end_is_an_error_text() -> None:
    assert window_lines(TEXT, start=11) == "error: the file has 10 lines"


def test_an_empty_file_has_no_lines_to_show() -> None:
    assert window_lines("") == "error: the file has 0 lines"


def test_the_limit_is_never_more_than_300_or_less_than_one() -> None:
    big = "".join(f"{n}\n" for n in range(1, 401))
    out = window_lines(big, limit=10_000).split("\n")
    assert len(out) == MAX_LINES + 1  # 300 lines and the footer
    assert out[-1] == "... 100 more lines, call again with start=301"
    assert window_lines(TEXT, limit=0).startswith("1: line 1\n")
    assert window_lines(TEXT, limit=-5).count("\n") == 1  # one line plus the footer
