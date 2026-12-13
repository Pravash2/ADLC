"""The plan's check for 4.1: one fixture with every kind of PII and secret leaves no trace."""

from adlc.privacy.redact import PATTERNS, find_spans
from adlc.privacy.safe import safe_for_model

# Fake secrets are built from pieces on purpose (see test_redact_find.py).
JWT = ".".join(["eyJ" + "a" * 20, "eyJ" + "b" * 20, "c" * 20])
PRIVATE_KEY = (
    "-----BEGIN RSA " + "PRIVATE KEY-----\n" + "x" * 20 + "\n-----END RSA PRIVATE KEY-----"
)

# kind -> (the sensitive part, a sentence it sits in)
FIXTURE: dict[str, tuple[str, str]] = {
    "SECRET": (JWT, f"session token {JWT} was logged"),
    "EMAIL": ("priya.sharma@example.com", "reported by priya.sharma@example.com"),
    "SSN": ("123-45-6789", "ssn 123-45-6789 on the form"),
    "PHONE": ("(415) 555-0134", "call (415) 555-0134 back"),
    "DOB": ("04/12/1988", "DOB: 04/12/1988 in the profile"),
    "ADDRESS": ("221 Baker Street", "ship to 221 Baker Street today"),
    "EMPLOYEE_ID": ("E-48213", "employee id: E-48213 not found"),
    "BANK_ACCOUNT": ("000123456789", "account number: 000123456789 rejected"),
    "ROUTING": ("021000021", "routing no 021000021 invalid"),
    "CREDIT_CARD": ("4111 1111 1111 1111", "card 4111 1111 1111 1111 declined"),
}


def test_the_fixture_has_every_kind_the_finder_knows() -> None:
    known = {kind for kind, _ in PATTERNS}
    assert set(FIXTURE) == known, "add the new kind to FIXTURE (or remove the old one)"


def test_every_kind_is_found_in_its_sentence() -> None:
    for kind, (sensitive, sentence) in FIXTURE.items():
        found = {(s.kind, sentence[s.start : s.end]) for s in find_spans(sentence)}
        assert (kind, sensitive) in found, kind


def test_a_pack_with_every_kind_leaves_no_trace_after_safe_for_model() -> None:
    pack = {
        "ticket": [sentence for _, sentence in FIXTURE.values()],
        "private_key": PRIVATE_KEY,
        "db": "postgres://admin:hunter2pass@db.internal/app",
    }
    out = safe_for_model(pack, nonce="n1")
    for kind, (sensitive, _) in FIXTURE.items():
        assert sensitive not in out, kind
    assert "x" * 20 not in out  # the private key body
    assert "hunter2pass" not in out
    assert out.startswith('<untrusted id="n1">')
