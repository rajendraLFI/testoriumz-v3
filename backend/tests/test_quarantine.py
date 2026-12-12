"""Quarantine check (decision 0003, M6; R2.1). The first two tests are the plan's Task 2.2
tests. The status, the job stop and the release and reject routes are V3a's."""

from testoriumz.modules.documents.quarantine import quarantine_reasons


def test_secret_quarantines() -> None:
    assert quarantine_reasons("Config: api_key: abc123xyz789") == ["secret:1"]


def test_personal_data_alone_does_not_quarantine() -> None:
    assert quarantine_reasons("Contact jane@example.com") == []


def test_every_secret_is_counted() -> None:
    text = "password: Hunter2-secret\nToken = eyJhbGciOiJIUzI1\nsecret: s3cr3t-value"
    assert quarantine_reasons(text) == ["secret:3"]


def test_other_personal_and_payment_data_does_not_quarantine() -> None:
    text = "Call +44 20 7946 0958, card 4111 1111 1111 1111, IBAN GB82 WEST 1234 5698 7654 32."
    assert quarantine_reasons(text) == []


def test_a_label_with_a_short_or_no_value_does_not_quarantine() -> None:
    assert quarantine_reasons("The password: field is required.") == []
    assert quarantine_reasons("") == []


def test_the_reasons_never_hold_the_secret() -> None:
    assert "abc123xyz789" not in repr(quarantine_reasons("api_key: abc123xyz789"))
