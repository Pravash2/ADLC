"""Why money is Decimal, and what a cap check looks like."""

from decimal import Decimal

print(0.1 + 0.2)  # float: 0.30000000000000004
print(Decimal("0.1") + Decimal("0.2"))  # Decimal: 0.3, exact

PRICE_PER_MILLION = Decimal("2.00")
CAP = Decimal("0.60")
spent = Decimal("0.50")


def check(worst: Decimal) -> None:
    if spent + worst > CAP:  # strictly over -> refuse; exactly at the cap is fine
        raise RuntimeError(f"would be {spent + worst}, cap is {CAP}")


check(Decimal("0.10"))  # 0.60 == cap: allowed
cost = 150_000 * PRICE_PER_MILLION / Decimal(1_000_000)
print("150k tokens cost", cost)  # 0.30
check(Decimal("0.11"))  # 0.61 > cap: raises
