from adlc.privacy.redact import Span, merge_spans, redact_text


def test_nothing_to_merge() -> None:
    assert merge_spans([]) == []


def test_spans_that_do_not_touch_stay_separate_and_come_out_sorted() -> None:
    a, b = Span("EMAIL", 0, 5), Span("SSN", 10, 15)
    assert merge_spans([b, a]) == [a, b]


def test_spans_that_only_touch_are_not_merged() -> None:
    a, b = Span("EMAIL", 0, 5), Span("SSN", 5, 9)
    assert merge_spans([a, b]) == [a, b]


def test_a_partial_overlap_becomes_one_span_covering_both() -> None:
    assert merge_spans([Span("SECRET", 0, 5), Span("EMAIL", 3, 12)]) == [Span("SECRET", 0, 12)]


def test_a_span_inside_another_is_absorbed() -> None:
    assert merge_spans([Span("SECRET", 0, 20), Span("EMAIL", 3, 8)]) == [Span("SECRET", 0, 20)]


def test_a_chain_of_overlaps_becomes_one_span() -> None:
    spans = [Span("A", 0, 5), Span("B", 4, 9), Span("C", 8, 14)]
    assert merge_spans(spans) == [Span("A", 0, 14)]


def test_text_with_nothing_sensitive_comes_back_unchanged() -> None:
    assert redact_text("") == ""
    assert redact_text("KeyError at app/answer.py line 12") == "KeyError at app/answer.py line 12"


def test_each_finding_is_replaced_and_the_words_around_it_stay() -> None:
    text = "Reported by priya.sharma@example.com, +91 98765 43210."
    assert redact_text(text) == "Reported by [REDACTED_EMAIL], [REDACTED_PHONE]."


def test_only_the_number_is_hidden_not_the_words_before_it() -> None:
    assert redact_text("account number: 000123456789 failed") == (
        "account number: [REDACTED_BANK_ACCOUNT] failed"
    )


def test_several_findings_of_different_lengths_all_land_in_the_right_place() -> None:
    text = "a@b.co and 123-45-6789 and long.address@example.org end"
    assert redact_text(text) == "[REDACTED_EMAIL] and [REDACTED_SSN] and [REDACTED_EMAIL] end"


def test_a_password_in_a_url_is_hidden_even_when_an_email_pattern_overlaps_it() -> None:
    out = redact_text("db postgres://admin:hunter2pass@db.internal/app")
    assert "hunter2pass" not in out
    assert "admin" not in out
    assert "[REDACTED_SECRET]" in out


def test_redacting_twice_changes_nothing_more() -> None:
    once = redact_text("mail a@b.co, ssn 123-45-6789")
    assert redact_text(once) == once


def test_newlines_and_other_text_are_kept() -> None:
    assert redact_text("line one\nmail a@b.co\nline three") == (
        "line one\nmail [REDACTED_EMAIL]\nline three"
    )
