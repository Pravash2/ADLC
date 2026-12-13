"""The Learning page's numbers and suggestions, from gate decisions alone."""

from datetime import UTC, datetime, timedelta

from adlc.api.learning import Decided, summarize, themes_of

T0 = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def row(key: str, decision: str, comment: str = "", gate: str = "rca", hours: int = 0) -> Decided:
    return Decided(key, gate, decision, comment, "Ada", T0 + timedelta(hours=hours))


def test_reasons_are_sorted_into_themes_by_their_words() -> None:
    assert [t.code for t in themes_of("Wrong cause, and no test for it")] == [
        "wrong_cause",
        "tests",
    ]
    assert themes_of("looks fine") == []


def test_the_first_try_rate_counts_only_each_tickets_first_answer_at_gate_one() -> None:
    rows = [
        row("A-1", "changes_requested", "the root cause is a symptom", hours=0),
        row("A-1", "approved", hours=1),  # approved on the second try
        row("A-2", "approved", hours=2),
        row("A-2", "approved", gate="merge", hours=3),
    ]
    found = summarize(rows)
    assert found["first_try_rate"] == 0.5
    assert found["gates"] == [
        {"gate": "rca", "approved": 2, "rejected": 0, "changes_requested": 1},  # Gate 1 first
        {"gate": "merge", "approved": 1, "rejected": 0, "changes_requested": 0},
    ]
    assert found["themes"][0]["code"] == "wrong_cause" and found["themes"][0]["tickets"] == ["A-1"]


def test_most_common_theme_first_and_unmatched_reasons_are_counted() -> None:
    rows = [
        row("A-1", "rejected", "too big, unrelated refactor"),
        row("A-2", "rejected", "change is too large"),
        row("A-3", "rejected", "no regression test"),
        row("A-4", "rejected", "I just do not like it"),
    ]
    found = summarize(rows)
    assert [t["code"] for t in found["themes"]] == ["too_big", "tests"]
    assert found["unmatched"] == 1 and len(found["reasons"]) == 4


def test_nothing_decided_yet_is_not_a_zero_rate() -> None:
    found = summarize([])
    assert found["first_try_rate"] is None and found["themes"] == [] and found["decisions"] == 0
