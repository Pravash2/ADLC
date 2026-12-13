from decimal import Decimal

from adlc.core.config import Caps
from adlc.core.intake import can_claim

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
    max_concurrent_runs=2,
)


def test_free_slot_means_claim() -> None:
    assert can_claim(1, Decimal("3"), False, CAPS) is None


def test_full_slots_block() -> None:
    assert can_claim(2, Decimal("3"), False, CAPS) == "too many active runs"


def test_day_cap_blocks_at_exactly_the_cap() -> None:
    assert can_claim(0, Decimal("25"), False, CAPS) == "day cap reached"
    assert can_claim(0, Decimal("24.99"), False, CAPS) is None


def test_pause_wins_over_everything() -> None:
    assert can_claim(0, Decimal("0"), True, CAPS) == "paused"
    assert can_claim(5, Decimal("99"), True, CAPS) == "paused"
