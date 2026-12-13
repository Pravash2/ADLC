import random

import pytest

from adlc.privacy.redact import find_spans, redact_data, redact_text


def test_a_run_of_sixteen_digits_inside_a_sha_is_not_a_card_number() -> None:
    sha = "1234567890123456" + "abcdef" * 4
    assert redact_text(sha) == sha
    assert redact_text("c" + "1234567890123456" + "d" * 23) == "c" + "1234567890123456" + "d" * 23


def test_no_random_sha_is_ever_changed() -> None:
    rng = random.Random(2026)  # 20,000 shas: before the fix about 30 of them were damaged
    for _ in range(20_000):
        sha = "".join(rng.choice("0123456789abcdef") for _ in range(40))
        assert redact_text(sha) == sha


@pytest.mark.parametrize(
    "text",
    [
        "card 4111 1111 1111 1111 ok",
        "card: 4111-1111-1111-1111.",
        "(4111111111111111)",
        "4111111111111111",
    ],
)
def test_a_real_looking_card_number_is_still_found(text: str) -> None:
    assert [s.kind for s in find_spans(text)] == ["CREDIT_CARD"]


def test_a_whole_data_structure_with_shas_keeps_them() -> None:
    sha = "9" * 16 + "e" * 24
    data = {"base_sha": sha, "commits": [{"sha": sha}], "note": "mail a" + "@b.com"}
    out = redact_data(data)
    assert out["base_sha"] == sha
    assert out["commits"][0]["sha"] == sha
    assert "[REDACTED_EMAIL]" in out["note"]
