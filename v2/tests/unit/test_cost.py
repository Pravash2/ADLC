from decimal import Decimal

import pytest

from adlc.core.config import Caps, Prices
from adlc.core.cost import (
    Budget,
    BudgetExceeded,
    Deadline,
    DeadlineExceeded,
    cost_of,
    worst_case,
)
from adlc.llm.types import Usage

SONNET = Prices(
    input=Decimal("2.00"),
    cache_write=Decimal("2.50"),
    cache_read=Decimal("0.10"),
    output=Decimal("10.00"),
)
CAPS = Caps(
    rca_steps=15,
    rca_usd=Decimal("0.60"),
    rca_minutes=10,
    fix_steps=25,
    fix_attempts=3,
    fix_usd=Decimal("1.40"),
    fix_minutes=20,
    run_usd=Decimal("2.05"),
    day_usd=Decimal("25"),
    max_concurrent_runs=3,
)


def test_one_million_of_each_token_costs_14_60() -> None:
    usage = Usage(input=1_000_000, cache_write=1_000_000, cache_read=1_000_000, output=1_000_000)
    assert cost_of(usage, SONNET) == Decimal("14.60")


def test_cost_is_exact_decimal_and_zero_is_zero() -> None:
    assert cost_of(Usage(input=1), SONNET) == Decimal("0.000002")
    assert cost_of(Usage(), SONNET) == Decimal("0")


def test_worst_case_assumes_all_output_used() -> None:
    # 400 chars -> 101 estimated input tokens; 1000 output tokens
    expected = (101 * Decimal("2.00") + 1000 * Decimal("10.00")) / Decimal(1_000_000)
    assert worst_case(400, 1000, SONNET) == expected


def test_charge_adds_up_per_stage() -> None:
    b = Budget(CAPS)
    first = b.charge("rca", Usage(input=1_000_000), SONNET)
    b.charge("rca", Usage(output=100_000), SONNET)
    b.charge("fix", Usage(input=500_000), SONNET)
    assert first == Decimal("2.00")
    assert b.spent == {"rca": Decimal("3.00"), "fix": Decimal("1.00")}
    assert b.total == Decimal("4.00")


def test_check_allows_exactly_the_cap_and_changes_nothing() -> None:
    b = Budget(CAPS)
    b.check("rca", Decimal("0.60"))
    assert b.spent == {}


def test_check_refuses_over_the_stage_cap() -> None:
    b = Budget(CAPS, {"rca": Decimal("0.50")})
    with pytest.raises(BudgetExceeded) as err:
        b.check("rca", Decimal("0.11"))
    assert err.value.stage == "rca"


def test_check_refuses_over_the_run_cap_even_if_the_stage_is_fine() -> None:
    b = Budget(CAPS, {"rca": Decimal("0.60"), "triage": Decimal("0.90")})
    with pytest.raises(BudgetExceeded) as err:
        b.check("fix", Decimal("0.60"))  # fix 0.60 is fine, but run 2.10 > 2.05
    assert err.value.stage == "run"


def test_state_round_trip_keeps_exact_decimals() -> None:
    b = Budget(CAPS, {"rca": Decimal("0.123456")})
    saved = b.to_state()
    assert saved == {"rca": "0.123456"}
    assert Budget.from_state(CAPS, saved).spent == b.spent
    assert Budget.from_state(CAPS, None).spent == {}


def test_deadline_stops_the_next_call_after_time_is_up() -> None:
    now = [1000.0]
    d = Deadline("rca", minutes=10, clock=lambda: now[0])
    d.check()
    now[0] += 600  # exactly 10 minutes: still allowed
    d.check()
    now[0] += 1
    with pytest.raises(DeadlineExceeded) as err:
        d.check()
    assert err.value.stage == "rca"
