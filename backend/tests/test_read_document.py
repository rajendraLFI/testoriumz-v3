"""From a file to blocks, status and warnings (Task 3a.3; decision 0016, P4 and P6).

The TXT and CSV readers are ours, so these run everywhere. Docling's readers are tested
with golden files in `test_parsers.py` (marker `parse`).
"""

from pathlib import Path

from testoriumz.config import Settings
from testoriumz.modules.document_understanding.stages.s02_parse.blocks import RawItem
from testoriumz.modules.document_understanding.stages.s02_parse.read import (
    Reading,
    ReadOptions,
    read_document,
)

FIXTURES = Path(__file__).parent / "fixtures" / "documents"
OPTIONS = ReadOptions.from_settings(Settings(_env_file=None, env="test"))


def test_options_come_from_the_settings() -> None:
    settings = Settings(
        _env_file=None,
        env="test",
        parse_ocr_page_limit=7,
        parse_ocr_languages=("eng", "deu"),
        parse_tracked_changes="reject",
        parse_text_kept_min=0.9,
        parse_models_path="/models",
        parse_time_limit_seconds=60,
    )
    assert ReadOptions.from_settings(settings) == ReadOptions(
        ocr_page_limit=7,
        ocr_languages=("eng", "deu"),
        tracked_changes="reject",
        text_kept_min=0.9,
        models_path="/models",
        time_limit_seconds=60,
    )


def test_a_text_file_is_read_into_blocks_with_offsets() -> None:
    result = read_document("txt", (FIXTURES / "refunds.txt").read_bytes(), OPTIONS)
    assert [(b.kind, b.text, b.path) for b in result.blocks] == [
        ("heading", "Checkout", ("Checkout",)),
        ("paragraph", "Users pay by card.", ("Checkout",)),
        ("heading", "Refunds", ("Checkout", "Refunds")),
        ("list_item", "1. A refund goes back to the card.", ("Checkout", "Refunds")),
        ("list_item", "2. A refund takes 5 days.", ("Checkout", "Refunds")),
    ]
    assert all(result.text[b.start : b.end] == b.text for b in result.blocks)
    assert (result.parse_status, result.pages, result.quarantine_reasons) == ("parsed", None, [])
    assert result.parser["name"] == "text"
    assert result.parser["text_kept"] == 1.0 and result.parser["warnings"] == []


def test_a_csv_file_is_read_row_by_row() -> None:
    result = read_document("csv", (FIXTURES / "rules.csv").read_bytes(), OPTIONS)
    assert [b.text for b in result.blocks] == [
        "id | rule",
        "BR-1 | Refund within 30 days, to the card",
        "BR-2 | Free shipping",
    ]
    assert result.parser["text_kept"] == 1.0


def test_a_secret_puts_the_version_in_quarantine() -> None:
    result = read_document("txt", b"Login\n=====\n\napi_key: abc123xyz789\n", OPTIONS)
    assert result.quarantine_reasons == ["secret:1"]


def _reader(reading: Reading):  # type: ignore[no-untyped-def]
    def read(type_key: str, data: bytes, options: ReadOptions) -> Reading:
        return reading

    return read


def test_lost_text_is_a_warning_with_the_passages() -> None:
    reading = Reading(
        items=[RawItem("paragraph", "Refunds are paid within 30 days.", 1)],
        source_text="Refunds are paid within 30 days to the original card.",
        pages=1,
        parser={"name": "fake", "warnings": []},
    )
    result = read_document("pdf", b"", OPTIONS, reader=_reader(reading))
    assert result.parser["warnings"] == ["parser_text_lost"]
    assert result.parser["text_lost"] == ["to the original card"]
    assert result.parse_status == "parsed"


def test_too_many_scanned_pages_need_review_and_ocr_blocks_are_flagged() -> None:
    reading = Reading(
        items=[RawItem("paragraph", "Typed text.", 1), RawItem("paragraph", "Scanned text.", 2)],
        source_text="Typed text. Scanned text.",
        pages=2,
        parser={"name": "fake", "warnings": []},
        ocr_pages=(2,),
        ocr_pages_needed=1,
    )
    result = read_document("pdf", b"", OPTIONS, reader=_reader(reading))
    assert [b.flags for b in result.blocks] == [(), ("ocr",)]
    assert result.parse_status == "parsed"
    strict = ReadOptions(**{**OPTIONS.__dict__, "ocr_page_limit": 0})
    assert read_document("pdf", b"", strict, reader=_reader(reading)).parse_status == (
        "requires_review"
    )


def test_a_file_with_no_text_needs_review() -> None:
    result = read_document("txt", b"   \n\n", OPTIONS)
    assert result.blocks == [] and result.parse_status == "requires_review"
    assert result.parser["warnings"] == ["no_text"]
