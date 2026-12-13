from adlc.cli import decision_for
from adlc.core.models import GateAnswer
from adlc.graph.runner import gate_waiting


def test_gate_waiting_names_the_gate_or_none() -> None:
    assert gate_waiting(("gate_rca",)) == "rca"
    assert gate_waiting(("gate_merge",)) == "merge"
    assert gate_waiting(()) is None
    assert gate_waiting(("fix",)) is None


def test_each_command_answers_the_right_gate() -> None:
    assert decision_for("approve", "sam", "") == (
        "rca",
        GateAnswer(approve=True, by="sam"),
    )
    assert decision_for("reject", "sam", "wrong file") == (
        "rca",
        GateAnswer(approve=False, by="sam", note="wrong file"),
    )
    assert decision_for("merge", "sam", "") == (
        "merge",
        GateAnswer(merged=True, by="sam"),
    )
    assert decision_for("close", "sam", "") == (
        "merge",
        GateAnswer(merged=False, by="sam"),
    )
