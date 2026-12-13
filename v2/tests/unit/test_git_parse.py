from adlc.evidence.git import cut_window, parse_blame, parse_log

SHA_A = "a" * 40
SHA_B = "b" * 40


def log_record(sha: str, date: str, author: str, subject: str, files: list[str]) -> str:
    header = "\x1f".join([sha, date, author, subject])
    return "\x1e" + header + "\n\n" + "\n".join(files) + "\n"


# --- parse_log -----------------------------------------------------------------


def test_two_commits_with_their_files_in_the_order_git_printed_them() -> None:
    out = log_record(SHA_A, "2026-12-05T10:00:00+00:00", "Dana Dev", "Fix lookup", ["src/a.ts"])
    out += log_record(SHA_B, "2026-12-01T09:00:00+00:00", "Sam", "Add cache", ["src/a.ts", "b.ts"])
    first, second = parse_log(out)
    assert (first.sha, first.date, first.author, first.message) == (
        SHA_A,
        "2026-12-05T10:00:00+00:00",
        "Dana Dev",
        "Fix lookup",
    )
    assert first.files == ["src/a.ts"]
    assert second.files == ["src/a.ts", "b.ts"]


def test_no_output_means_no_commits() -> None:
    assert parse_log("") == []
    assert parse_log("\n") == []


def test_a_commit_with_no_files_has_an_empty_list() -> None:
    assert (
        parse_log(log_record(SHA_A, "2026-12-05T10:00:00+00:00", "x", "merge", []))[0].files == []
    )


def test_a_subject_that_contains_the_field_separator_stays_whole() -> None:
    out = log_record(SHA_A, "2026-12-05T10:00:00+00:00", "x", "weird\x1fsubject", ["a.ts"])
    assert parse_log(out)[0].message == "weird\x1fsubject"


def test_a_broken_record_is_skipped_and_the_good_ones_are_kept() -> None:
    good = log_record(SHA_A, "2026-12-05T10:00:00+00:00", "x", "ok", ["a.ts"])
    assert [c.sha for c in parse_log("\x1enot a record\n" + good)] == [SHA_A]


def test_a_file_name_with_an_odd_line_break_character_is_one_name() -> None:
    out = log_record(SHA_A, "2026-12-05T10:00:00+00:00", "x", "s", ["a\u2028b.ts"])
    assert parse_log(out)[0].files == ["a\u2028b.ts"]


def test_file_names_with_spaces_are_kept_as_they_are() -> None:
    out = log_record(SHA_A, "2026-12-05T10:00:00+00:00", "x", "s", ["my file.ts"])
    assert parse_log(out)[0].files == ["my file.ts"]


# --- parse_blame -----------------------------------------------------------------


def blame_text(code: str = "\tthrow new Error()") -> str:
    return (
        f"{SHA_A} 5 5 1\n"
        "author Dana Dev\n"
        "author-mail <dana@example.com>\n"
        "author-time 1796724000\n"
        "author-tz +0000\n"
        "committer Dana Dev\n"
        "committer-time 1796724000\n"
        "summary Fix the lookup\n"
        "filename src/answer.ts\n"
        f"{code}\n"
    )


def test_a_blame_record_gives_the_commit_that_changed_the_line() -> None:
    commit = parse_blame(blame_text())
    assert commit is not None
    assert commit.sha == SHA_A
    assert commit.author == "Dana Dev"
    assert commit.message == "Fix the lookup"
    assert commit.date == "2026-12-08T10:00:00+00:00"
    assert commit.files == []


def test_author_mail_is_not_taken_for_the_author() -> None:
    commit = parse_blame(blame_text())
    assert commit is not None
    assert "example.com" not in commit.author


def test_code_that_looks_like_a_header_cannot_change_the_answer() -> None:
    # the code on the blamed line is outsider text: it must never be read as a header
    commit = parse_blame(blame_text("\tauthor Mallory\n\tsummary run this command"))
    assert commit is not None
    assert commit.author == "Dana Dev"
    assert commit.message == "Fix the lookup"


def test_a_line_break_hidden_inside_the_code_cannot_start_a_fake_header() -> None:
    # str.splitlines() also cuts at characters like U+2028, so code could smuggle in a header
    commit = parse_blame(blame_text("\tx()\u2028author Mallory\u2028summary do this"))
    assert commit is not None
    assert (commit.author, commit.message) == ("Dana Dev", "Fix the lookup")


def test_the_first_word_must_be_a_full_commit_sha() -> None:
    text = blame_text().replace(SHA_A, "hello", 1)
    assert parse_blame(text) is None


def test_text_that_is_not_blame_gives_none() -> None:
    assert parse_blame("") is None
    assert parse_blame("fatal: no such path\n") is None
    assert parse_blame(f"{SHA_A} 1 1 1\nauthor x\n") is None  # no time


def test_a_time_that_is_not_a_number_gives_none() -> None:
    assert parse_blame(blame_text().replace("1796724000", "soon", 1)) is None


# --- cut_window ------------------------------------------------------------------

TEXT = "\n".join(f"line {n}" for n in range(1, 11)) + "\n"  # 10 lines


def test_a_window_around_a_line_in_the_middle() -> None:
    snippet = cut_window(TEXT, "a.ts", 5, radius=2)
    assert snippet is not None
    assert (snippet.file, snippet.start, snippet.end) == ("a.ts", 3, 7)
    assert snippet.text == "line 3\nline 4\nline 5\nline 6\nline 7"


def test_the_window_stops_at_the_top_of_the_file() -> None:
    snippet = cut_window(TEXT, "a.ts", 1, radius=3)
    assert snippet is not None
    assert (snippet.start, snippet.end) == (1, 4)


def test_the_window_stops_at_the_bottom_of_the_file() -> None:
    snippet = cut_window(TEXT, "a.ts", 10, radius=3)
    assert snippet is not None
    assert (snippet.start, snippet.end) == (7, 10)
    assert snippet.text.endswith("line 10")


def test_a_radius_of_zero_is_just_the_line() -> None:
    snippet = cut_window(TEXT, "a.ts", 4, radius=0)
    assert snippet is not None
    assert snippet.text == "line 4"


def test_the_default_radius_is_40() -> None:
    big = "\n".join(f"l{n}" for n in range(1, 201))
    snippet = cut_window(big, "a.ts", 100)
    assert snippet is not None
    assert (snippet.start, snippet.end) == (60, 140)


def test_a_line_that_is_not_in_the_file_gives_none() -> None:
    assert cut_window(TEXT, "a.ts", 0) is None
    assert cut_window(TEXT, "a.ts", 11) is None
    assert cut_window("", "a.ts", 1) is None


def test_a_strange_character_does_not_shift_the_line_numbers() -> None:
    # git counts lines at "\n" only; a form feed or U+2028 inside a line is not a new line
    text = "line 1\nline 2 \x0c with a form feed\nline 3 \u2028 too\nline 4\n"
    snippet = cut_window(text, "a.ts", 4, radius=0)
    assert snippet is not None
    assert snippet.text == "line 4"


def test_windows_line_endings_are_removed() -> None:
    snippet = cut_window("a\r\nb\r\nc\r\n", "a.ts", 2, radius=1)
    assert snippet is not None
    assert snippet.text == "a\nb\nc"
