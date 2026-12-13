from adlc.webhook import dedupe_key_for, sign, verify_signature

BODY = b'{"webhookEvent": "jira:issue_updated", "issue": {"key": "SCRUM-1"}}'


def test_a_correct_signature_passes() -> None:
    assert verify_signature("s3cret", BODY, sign("s3cret", BODY))


def test_a_missing_wrong_or_tampered_signature_fails() -> None:
    assert not verify_signature("s3cret", BODY, None)
    assert not verify_signature("s3cret", BODY, "")
    assert not verify_signature("s3cret", BODY, sign("other-secret", BODY))
    assert not verify_signature("s3cret", BODY + b" ", sign("s3cret", BODY))
    assert not verify_signature("s3cret", BODY, "sha256=zz")


def test_a_non_ascii_header_fails_instead_of_crashing() -> None:
    assert not verify_signature("s3cret", BODY, "sha256=é")


def test_the_same_bytes_get_the_same_key_and_other_bytes_do_not() -> None:
    assert dedupe_key_for(BODY, None) == dedupe_key_for(BODY, None)
    assert dedupe_key_for(BODY, None) != dedupe_key_for(BODY + b" ", None)


def test_jiras_own_identifier_wins_when_it_is_sent() -> None:
    assert dedupe_key_for(BODY, "abc-1") == dedupe_key_for(BODY + b" ", "abc-1")
    assert dedupe_key_for(BODY, "abc-1") != dedupe_key_for(BODY, "abc-2")
