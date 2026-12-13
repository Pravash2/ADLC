from dataclasses import dataclass


@dataclass
class Limits:
    max_active: int = 2
    day_cap: float = 25.0


def can_claim(
    active: int, spent_today: float, paused: bool, limits: Limits
) -> str | None:
    """Return None if we may claim, else the reason we may not."""
    if paused:
        return "paused"
    if spent_today >= limits.day_cap:
        return "day cap reached"
    if active >= limits.max_active:
        return "too many active runs"
    return None


print(
    can_claim(active=2, spent_today=3.0, paused=False, limits=Limits())
)  # too many active runs
print(can_claim(active=1, spent_today=3.0, paused=False, limits=Limits()))  # None
print(
    can_claim(active=0, spent_today=25.0, paused=False, limits=Limits())
)  # day cap reached
