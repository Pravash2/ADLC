"""Which legal topics we can answer, per state."""

COVERAGE = {
    "MH": ["tenancy", "consumer", "employment"],
    "DL": ["tenancy", "consumer"],
    "KA": ["tenancy", "employment"],
    "UP": ["tenancy", "consumer", "family"],
}


def check_coverage(state: str, topic: str) -> bool:
    """True if we have answers for this topic in this state."""
    return topic in COVERAGE[state]
