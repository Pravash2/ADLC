import pytest

from adlc.privacy.redact import Span, find_spans

# Fake secrets are built from pieces on purpose: a whole key written in the file gets masked by
# tools that hide anything that looks like a key (that is what broke the first copy of this
# file), and it would trip secret scanners.
FAKE_ANTHROPIC = "sk-ant-" + "api03-" + "x" * 24
FAKE_GITHUB = "ghp" + "_" + "x" * 30
FAKE_AWS = "AKIA" + "X" * 16
FAKE_JWT = ".".join(["eyJ" + "a" * 20, "eyJ" + "b" * 20, "c" * 20])
FAKE_BEARER = "z" * 30
FAKE_PRIVATE_KEY = (
    "-----BEGIN RSA " + "PRIVATE KEY-----\n" + "x" * 20 + "\n-----END RSA PRIVATE KEY-----"
)


def hidden(text: str) -> list[tuple[str, str]]:
    """(kind, the exact text that would be hidden) for each finding."""
    return [(s.kind, text[s.start : s.end]) for s in find_spans(text)]


@pytest.mark.parametrize(
    ("text", "kind", "secret"),
    [
        ("mail priya.sharma@example.com now", "EMAIL", "priya.sharma@example.com"),
        ("ssn 123-45-6789 on file", "SSN", "123-45-6789"),
        ("call (415) 555-0134 today", "PHONE", "(415) 555-0134"),
        ("call 415-555-0134 today", "PHONE", "415-555-0134"),
        ("call +1 415 555 0134 today", "PHONE", "+1 415 555 0134"),
        ("call +91 98765 43210 today", "PHONE", "+91 98765 43210"),
        ("DOB: 04/12/1988", "DOB", "04/12/1988"),
        ("born 1988-04-12", "DOB", "1988-04-12"),
        ("lives at 221 Baker Street", "ADDRESS", "221 Baker Street"),
        ("employee id: E-48213", "EMPLOYEE_ID", "E-48213"),
        ("user_id=u83921", "EMPLOYEE_ID", "u83921"),
        ("account number: 000123456789", "BANK_ACCOUNT", "000123456789"),
        ("acct # 12345678", "BANK_ACCOUNT", "12345678"),
        ("routing no 021000021", "ROUTING", "021000021"),
        ("card 4111 1111 1111 1111", "CREDIT_CARD", "4111 1111 1111 1111"),
        (f"key {FAKE_ANTHROPIC}", "SECRET", FAKE_ANTHROPIC),
        (f"token {FAKE_GITHUB}", "SECRET", FAKE_GITHUB),
        (f"id {FAKE_AWS}", "SECRET", FAKE_AWS),
        (f"jwt {FAKE_JWT}", "SECRET", FAKE_JWT),
        (f"Authorization: Bearer {FAKE_BEARER}", "SECRET", FAKE_BEARER),
        (
            "db postgres://admin:hunter2pass@db.internal/app",
            "SECRET",
            "admin:hunter2pass",
        ),
        (f"key:\n{FAKE_PRIVATE_KEY}\nend", "SECRET", FAKE_PRIVATE_KEY),
    ],
)
def test_each_kind_is_found_and_only_the_sensitive_part_is_marked(
    text: str, kind: str, secret: str
) -> None:
    assert (kind, secret) in hidden(text)


def test_spans_are_sorted_by_start() -> None:
    spans = find_spans("a@b.co then 123-45-6789 then c@d.co")
    assert [s.start for s in spans] == sorted(s.start for s in spans)
    assert len(spans) == 3


def test_a_span_points_into_the_original_text() -> None:
    text = "mail a@b.co"
    assert find_spans(text) == [Span("EMAIL", 5, 11)]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Traceback: KeyError at app/answer.py line 1234",
        "release 1.4.2 deployed at 2026-12-09T10:15:30Z",
        "index.android.bundle:1:23456",
        "request id 550e8400-e29b-41d4-a716-446655440000",
        "retry after 3000 ms, 12 users affected",
    ],
)
def test_ordinary_log_and_code_text_is_left_alone(text: str) -> None:
    assert find_spans(text) == []
