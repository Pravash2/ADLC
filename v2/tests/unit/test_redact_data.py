import copy

import pytest

from adlc.privacy.redact import redact_data


def test_plain_values_pass_through() -> None:
    assert redact_data(None) is None
    assert redact_data(True) is True
    assert redact_data(42) == 42
    assert redact_data(1.5) == 1.5
    assert redact_data("KeyError at line 12") == "KeyError at line 12"


def test_a_string_is_redacted() -> None:
    assert redact_data("mail a@b.co") == "mail [REDACTED_EMAIL]"


def test_the_shape_is_kept_and_every_string_inside_is_redacted() -> None:
    data = {"a": ["x@y.co", {"b": ("123-45-6789", 7)}], "n": 3}
    assert redact_data(data) == {
        "a": ["[REDACTED_EMAIL]", {"b": ("[REDACTED_SSN]", 7)}],
        "n": 3,
    }


def test_a_tuple_stays_a_tuple_and_a_list_stays_a_list() -> None:
    assert redact_data(("a@b.co",)) == ("[REDACTED_EMAIL]",)
    assert redact_data(["a@b.co"]) == ["[REDACTED_EMAIL]"]


def test_dict_keys_are_redacted_too() -> None:
    assert redact_data({"a@b.co": 3}) == {"[REDACTED_EMAIL]": 3}


def test_the_input_is_not_changed() -> None:
    data = {"users": ["a@b.co"], "n": {"ssn": "123-45-6789"}}
    before = copy.deepcopy(data)
    redact_data(data)
    assert data == before


def test_a_query_logs_result_comes_back_redacted() -> None:
    result = {
        "total": 2,
        "hits": [
            {
                "ts": "2026-12-09T10:15:30Z",
                "level": "error",
                "message": ("login failed for priya.sharma@example.com from +91 98765 43210"),
            },
            {
                "ts": "2026-12-09T10:15:31Z",
                "level": "error",
                "message": "KeyError: 'answer' in app/answer.py line 88",
            },
        ],
    }
    clean = redact_data(result)
    assert "example.com" not in str(clean)
    assert "98765" not in str(clean)
    assert clean["total"] == 2
    assert clean["hits"][0]["ts"] == "2026-12-09T10:15:30Z"  # timestamps survive
    assert clean["hits"][1]["message"] == "KeyError: 'answer' in app/answer.py line 88"


def test_a_git_blame_result_loses_emails_but_names_stay_a_known_limit() -> None:
    blame = [
        {
            "line": 88,
            "commit": "a1b2c3d",
            "author": "Dana Whitfield",
            "email": "dana.whitfield@example.com",
            "summary": "fix lookup for support@example.com tickets",
        }
    ]
    clean = redact_data(blame)
    assert clean[0]["email"] == "[REDACTED_EMAIL]"
    assert "example.com" not in str(clean)
    assert clean[0]["commit"] == "a1b2c3d"
    assert clean[0]["line"] == 88
    # Regex cannot find a person's name. That is the Presidio upgrade (needs your OK).
    assert clean[0]["author"] == "Dana Whitfield"


@pytest.mark.parametrize("bad", [b"bytes", {1, 2}, object(), {"k": object()}, [b"x"]])
def test_a_type_it_cannot_look_inside_is_refused_not_passed_on(bad: object) -> None:
    with pytest.raises(TypeError):
        redact_data(bad)
