import pytest

from adlc.core.models import LabelChange
from adlc.graph.gates import LabelDecision, label_refusal, read_decision

READY, YES, NO = "ready", "approved", "rejected"
BOT_REASON = "the agent cannot approve its own work"
NOBODY_REASON = "no approvers are configured, so a label cannot approve"


def history(*rows: str) -> list[LabelChange]:
    """Each row is "+label who" (added) or "-label who" (removed)."""
    changes = []
    for row in rows:
        what, by = row.split()
        action = "added" if what[0] == "+" else "removed"
        changes.append(LabelChange(label=what[1:], action=action, by=by))
    return changes


def read(*rows: str) -> LabelDecision | None:
    return read_decision(history(*rows), READY, YES, NO)


# --- reading the history ---------------------------------------------------------------------


def test_an_approval_after_the_rca_was_posted() -> None:
    assert read("+ready agent", "+approved sam") == LabelDecision(True, "sam")


def test_a_rejection() -> None:
    assert read("+ready agent", "+rejected priya") == LabelDecision(False, "priya")


def test_no_answer_yet() -> None:
    assert read("+ready agent") is None
    assert read() is None
    assert read("+ready agent", "+urgent sam") is None  # other labels mean nothing


def test_without_the_ready_label_nothing_counts() -> None:
    assert read("+approved sam") is None


def test_an_answer_given_before_the_rca_existed_does_not_count() -> None:
    assert read("+approved mallory", "+ready agent") is None


def test_only_the_last_time_ready_was_added_matters() -> None:
    rows = ("+ready agent", "+approved sam", "-ready agent", "+ready agent")
    assert read(*rows) is None  # that yes was for the older RCA
    assert read(*rows, "+rejected priya") == LabelDecision(False, "priya")


def test_a_removed_label_no_longer_counts() -> None:
    assert read("+ready agent", "+approved sam", "-approved sam") is None


def test_after_a_removal_the_next_person_is_the_one_who_counts() -> None:
    rows = ("+ready agent", "+approved mallory", "-approved agent", "+approved sam")
    assert read(*rows) == LabelDecision(True, "sam")


def test_a_no_beats_a_yes_in_either_order() -> None:
    expected = LabelDecision(False, "priya")
    assert read("+ready agent", "+approved sam", "+rejected priya") == expected
    assert read("+ready agent", "+rejected priya", "+approved sam") == expected


def test_withdrawing_the_no_leaves_the_yes() -> None:
    rows = ("+ready agent", "+rejected priya", "+approved sam", "-rejected priya")
    assert read(*rows) == LabelDecision(True, "sam")


def test_removing_a_label_that_was_never_added_is_harmless() -> None:
    assert read("+ready agent", "-approved sam") is None


# --- who may answer with a label -------------------------------------------------------------


@pytest.mark.parametrize("by", ["agent", "AGENT", " Agent "])
def test_the_bot_can_never_approve(by: str) -> None:
    assert label_refusal(by, ["agent", "sam"], "agent") == BOT_REASON  # even if listed


def test_with_no_approvers_a_label_cannot_approve() -> None:
    assert label_refusal("sam", [], "agent") == NOBODY_REASON


def test_the_bot_rule_comes_before_the_empty_list_rule() -> None:
    assert label_refusal("agent", [], "agent") == BOT_REASON


def test_a_listed_approver_may_answer() -> None:
    assert label_refusal("Sam", ["sam"], "agent") is None


def test_anyone_else_is_refused() -> None:
    assert label_refusal("mallory", ["sam"], "agent") == (
        "mallory is not an approver for this service"
    )
