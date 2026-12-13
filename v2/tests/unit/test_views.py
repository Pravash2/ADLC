"""Small pieces of what the dashboard is shown."""

import pytest

from adlc.api.views import ships_as


@pytest.mark.parametrize(
    ("branch", "shown"),
    [
        ("ota/1.0.6", "OTA update to Staging (ota/1.0.6)"),
        ("release/1.0.6", "Store release (release/1.0.6)"),
        ("main", "Merge into main"),
        (None, None),
    ],
)
def test_where_a_merged_fix_ships(branch: str | None, shown: str | None) -> None:
    assert ships_as(branch) == shown
