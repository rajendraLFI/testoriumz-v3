"""The masker (decision 0003, M1 and M2). The first eight tests are the 22-phase plan's
Task 1.2 tests, with the path rules of plan §1.3."""

from testoriumz.llm.redact import Masker


def test_email_is_masked_and_restored() -> None:
    m = Masker(salt="t1")
    masked = m.mask("Contact john.doe@bank.com for access.")
    assert "john.doe@bank.com" not in masked
    assert "«EMAIL_" in masked
    assert m.unmask(masked) == "Contact john.doe@bank.com for access."


def test_same_value_same_placeholder_across_maskers() -> None:
    a = Masker(salt="t1").mask("x a@b.com")
    b = Masker(salt="t1").mask("x a@b.com")
    assert a == b


def test_luhn_valid_card_masked_invalid_kept() -> None:
    m = Masker(salt="t1")
    assert "«CARD_" in m.mask("Card 4111 1111 1111 1111 is test.")
    assert "4111 1111 1111 1112" in m.mask("Ref 4111 1111 1111 1112 here.")


def test_secret_value_masked_label_kept() -> None:
    m = Masker(salt="t1")
    out = m.mask("api_key: sk_live_ABCDEF123456")
    assert out.startswith("api_key: «SECRET_")
    assert "sk_live" not in out


def test_phone_masked() -> None:
    assert "«PHONE_" in Masker(salt="t1").mask("Call +91 98765 43210 now")


def test_business_values_untouched() -> None:
    text = "FT-012: limit ₹50,000 per day from 2026-12-11, uptime 99.9%, ref 1,00,000."
    assert Masker(salt="t1").mask(text) == text


def test_counts_by_kind() -> None:
    m = Masker(salt="t1")
    m.mask("a@b.com c@d.com +91 98765 43210")
    assert m.counts() == {"EMAIL": 2, "PHONE": 1}


def test_unmask_ignores_unknown_placeholder() -> None:
    assert Masker(salt="t1").unmask("«EMAIL_000000»") == "«EMAIL_000000»"


# ---- added for V3 ------------------------------------------------------------------------


def test_iban_masked() -> None:
    m = Masker(salt="t1")
    out = m.mask("Pay to DE89 3704 0044 0532 0130 00 by Friday.")
    assert "«IBAN_" in out and "3704" not in out
    assert m.unmask(out) == "Pay to DE89 3704 0044 0532 0130 00 by Friday."


def test_other_secret_labels() -> None:
    m = Masker(salt="t1")
    for text in ("password = hunter2hunter", "Token: eyJhbGciOi", "secret=abcdef1"):
        assert "«SECRET_" in m.mask(text), text
    assert m.counts() == {"SECRET": 3}


def test_a_short_value_after_a_label_is_not_a_secret() -> None:
    assert Masker(salt="t1").mask("password: none") == "password: none"


def test_the_same_value_twice_gets_one_placeholder_and_both_come_back() -> None:
    m = Masker(salt="t1")
    masked = m.mask("a@b.com wrote to a@b.com")
    assert masked.count("«EMAIL_") == 2 and len(set(masked.split())) == 3
    assert m.unmask(masked) == "a@b.com wrote to a@b.com"


def test_a_different_salt_gives_a_different_placeholder() -> None:
    assert Masker(salt="t1").mask("a@b.com") != Masker(salt="t2").mask("a@b.com")


def test_placeholders_hold_no_part_of_the_value() -> None:
    out = Masker(salt="t1").mask("jane.smith@example.org")
    assert "jane" not in out and "example" not in out


def test_a_number_at_the_end_of_a_sentence_is_still_masked() -> None:
    m = Masker(salt="t1")
    out = m.mask("Call +44 20 7946 0958. Card 4111 1111 1111 1111.")
    assert "7946" not in out and "4111" not in out
    assert out.endswith("».") and m.counts() == {"CARD": 1, "PHONE": 1}


def test_decimals_and_ids_stay() -> None:
    text = "Version 1234567890.5 and ID 12.3456789012 and REF-1234567890 stay."
    assert Masker(salt="t1").mask(text) == text
