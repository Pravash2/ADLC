from adlc.graph.recovery import plan_recovery
from adlc.graph.runner import RunView


def test_no_checkpoint_means_start_again() -> None:
    assert plan_recovery(None) == "restart"


def test_a_run_waiting_at_a_gate_only_lost_its_parked_event() -> None:
    assert plan_recovery(RunView(key="A-1", waiting_on="rca", outcome=None)) == "mark_parked"


def test_a_finished_run_only_lost_its_finished_event() -> None:
    assert plan_recovery(RunView(key="A-1", waiting_on=None, outcome="merged")) == "mark_finished"


def test_a_run_cut_off_in_the_middle_continues() -> None:
    assert plan_recovery(RunView(key="A-1", waiting_on=None, outcome=None)) == "continue"
