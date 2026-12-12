"""Golden-file tests of the readers (Task 3a.3; decision 0016, P8). Marker `parse`: they
need Docling and Tesseract, so they run in the parse image and are skipped elsewhere.

Each made-up document in tests/fixtures/documents has `<name>.expected.json`: the blocks,
the status and the warnings. `TZ_WRITE_GOLDEN=1` writes them from the current output;
check every block against the document by hand before committing them.
"""

import io
import json
import os
from pathlib import Path
from typing import Any

import pytest

from testoriumz.config import Settings
from testoriumz.modules.document_understanding.stages.s02_parse.read import (
    ReadOptions,
    ReadResult,
    read_document,
)

pytestmark = pytest.mark.parse
pytest.importorskip("docling", reason="Docling is only in the parse image")

FIXTURES = Path(__file__).parent / "fixtures" / "documents"
OPTIONS = ReadOptions.from_settings(Settings(_env_file=None, env="test"))
OPTIONS = ReadOptions(**{**OPTIONS.__dict__, "models_path": os.environ.get("TZ_PARSE_MODELS_PATH")})
FILES = [
    ("refunds.docx", "docx"),
    ("checkout.pdf", "pdf"),
    ("rules.xlsx", "xlsx"),
    ("checkout.md", "md"),
    ("refunds.txt", "txt"),
    ("rules.csv", "csv"),
]


def _summary(result: ReadResult) -> dict[str, Any]:
    return {
        "parse_status": result.parse_status,
        "pages": result.pages,
        "warnings": sorted(result.parser["warnings"]),
        "blocks": [
            {
                "kind": b.kind,
                "text": b.text,
                "page": b.page,
                "path": list(b.path),
                "level": b.level,
                "flags": list(b.flags),
            }
            for b in result.blocks
        ],
    }


@pytest.fixture(scope="module")
def results() -> dict[str, ReadResult]:
    return {
        name: read_document(type_key, (FIXTURES / name).read_bytes(), OPTIONS)
        for name, type_key in FILES
    }


@pytest.mark.parametrize("name", [name for name, _ in FILES])
def test_blocks_match_the_golden_file(name: str, results: dict[str, ReadResult]) -> None:
    result = results[name]
    golden = FIXTURES / f"{name}.expected.json"
    actual = _summary(result)
    if os.environ.get("TZ_WRITE_GOLDEN") == "1":
        golden.write_text(json.dumps(actual, indent=2, ensure_ascii=False) + "\n", "utf-8")
    assert actual == json.loads(golden.read_text("utf-8"))
    assert all(result.text[b.start : b.end] == b.text for b in result.blocks)
    assert result.parser["text_kept"] >= OPTIONS.text_kept_min, result.parser["text_lost"]


def test_word_tracked_changes_and_nested_tables_are_counted(
    results: dict[str, ReadResult],
) -> None:
    parser = results["refunds.docx"].parser
    assert parser["tracked_changes"]["insertions"] == 2
    # Docling reads this table two deep itself, so no row comes from the XML.
    assert parser["counts"]["nested_tables"] == 2
    assert parser["counts"]["deep_table_rows"] == 0
    assert set(parser["versions"]) >= {"docling", "docling-core", "tesseract"}


def test_the_scanned_page_is_read_by_ocr(results: dict[str, ReadResult]) -> None:
    result = results["checkout.pdf"]
    assert result.parser["ocr_pages"] == [2]
    scanned = [b for b in result.blocks if "ocr" in b.flags]
    assert scanned and all(b.page == 2 for b in scanned)
    # The layout model reads the scan's three close lines as one paragraph.
    assert any("Refunds go back to the card." in b.text for b in scanned)


def test_over_the_ocr_limit_the_text_pages_are_kept_and_a_person_reviews() -> None:
    strict = ReadOptions(**{**OPTIONS.__dict__, "ocr_page_limit": 0})
    result = read_document("pdf", (FIXTURES / "checkout.pdf").read_bytes(), strict)
    assert result.parse_status == "requires_review"
    assert "ocr_limit_exceeded" in result.parser["warnings"]
    assert [b.page for b in result.blocks] and all(b.page == 1 for b in result.blocks)


def test_rejecting_tracked_changes_reads_the_text_before_review() -> None:
    reject = ReadOptions(**{**OPTIONS.__dict__, "tracked_changes": "reject"})
    result = read_document("docx", (FIXTURES / "refunds.docx").read_bytes(), reject)
    texts = [b.text for b in result.blocks]
    assert "Shipping is not free." in texts
    assert not any("Gift cards" in t for t in texts)


def _word_doc() -> object:
    from docling.document_converter import DocumentConverter

    from testoriumz.modules.document_understanding.stages.s02_parse.tracked_changes import (
        resolve_tracked_changes,
    )

    accepted, _ = resolve_tracked_changes((FIXTURES / "refunds.docx").read_bytes(), "accept")
    from docling_core.types.io import DocumentStream

    stream = DocumentStream(name="refunds.docx", stream=io.BytesIO(accepted))
    return DocumentConverter().convert(stream).document


def test_rows_from_the_xml_follow_their_row_when_docling_drops_a_deep_table() -> None:
    from testoriumz.modules.document_understanding.stages.s02_parse.docling_reader import (
        to_raw_items,
    )

    doc = _word_doc()
    # As if Docling had dropped a table inside row 0 of the table one level deep.
    items, counts = to_raw_items(doc, [{0: ["From | the XML"]}])
    texts = [i.text for i in items]
    at = texts.index("Card | Refund in 5 days")
    assert texts[at + 1] == "From | the XML" and counts["deep_table_rows"] == 1
    # Row 2 holds a deeper table Docling read itself: XML rows for it are not added twice.
    items, _ = to_raw_items(doc, [{2: ["Online | Never"]}])
    assert [i.text for i in items].count("Online | Never") == 1
    # When the XML and Docling disagree on how many such tables there are, none is added.
    items, counts = to_raw_items(doc, [{}, {0: ["Guess"]}])
    assert "Guess" not in [i.text for i in items] and counts["nested_tables_unmatched"] == 1
