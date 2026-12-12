"""The text-kept check (decision 0016, P4): are the file's words all in the blocks?"""

from testoriumz.modules.document_understanding.stages.s02_parse.coverage import (
    text_kept,
)


def test_all_words_kept() -> None:
    result = text_kept("Users sign in. Orders are listed.", "Users sign in.\n\nOrders are listed.")
    assert result.ratio == 1.0 and result.missing == []


def test_a_dropped_passage_is_named() -> None:
    source = "Refunds are paid within 30 days to the original card. Shipping is free."
    blocks = "Refunds are paid within 30 days. Shipping is free."
    result = text_kept(source, blocks)
    assert result.missing == ["to the original card"]
    assert result.ratio == 9 / 13


def test_case_spacing_and_punctuation_do_not_count() -> None:
    assert text_kept("Pay   NOW, please!", "pay now please").ratio == 1.0


def test_words_the_parser_added_do_not_raise_the_ratio() -> None:
    assert text_kept("one two", "one two three four").ratio == 1.0


def test_empty_source_counts_as_kept() -> None:
    assert text_kept("", "anything").ratio == 1.0


def test_any_language_and_script() -> None:
    result = text_kept("Der Kunde zahlt. 顧客は支払う", "Der Kunde zahlt.")
    assert result.ratio < 1.0 and result.missing == ["顧客は支払う"]
