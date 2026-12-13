from legal_demo.answer import answer


def test_a_covered_topic_gets_an_answer() -> None:
    result = answer("Can my landlord keep the deposit?", state="MH")

    assert result == "[MH/tenancy] Answer to: Can my landlord keep the deposit?"


def test_an_uncovered_topic_is_declined_politely() -> None:
    result = answer("Who gets custody?", state="DL", topic="family")

    assert "not covered" in result


def test_every_state_covers_tenancy() -> None:
    for state in ("MH", "DL", "KA", "UP"):
        assert answer("Notice period?", state=state).startswith(f"[{state}/tenancy]")
