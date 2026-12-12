"""Word tracked changes, accepted or rejected before reading (decision 0016, P4).

Uses the made-up `refunds.docx` (tests/fixtures/documents): one inserted run, one deleted
run, one deleted paragraph mark, one inserted paragraph, and a table inside a table.
"""

import io
import zipfile
from pathlib import Path

import pytest

from testoriumz.modules.document_understanding.stages.s02_parse.tracked_changes import (
    docx_text,
    resolve_tracked_changes,
)

FIXTURES = Path(__file__).parent / "fixtures" / "documents"
DOCX = (FIXTURES / "refunds.docx").read_bytes()


def _part(data: bytes, name: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(name)


def _paragraphs(data: bytes) -> list[str]:
    return [p.strip() for p in docx_text(_part(data, "word/document.xml")).paragraphs]


def test_accepting_keeps_insertions_drops_deletions_and_joins_paragraphs() -> None:
    accepted, counts = resolve_tracked_changes(DOCX, "accept")
    paragraphs = _paragraphs(accepted)
    assert "Refunds are paid within 30 days to the original card." in paragraphs
    assert "Shipping is free." in paragraphs
    assert "Returns need a receipt and the original box." in paragraphs
    assert "Gift cards are never refunded." in paragraphs
    assert counts == {
        "insertions": 2,
        "deletions": 1,
        "moves": 0,
        "paragraph_marks": 2,
        "property_changes": 0,
        "rows": 0,
    }


def test_rejecting_gives_the_text_before_review() -> None:
    rejected, _ = resolve_tracked_changes(DOCX, "reject")
    paragraphs = _paragraphs(rejected)
    assert "Refunds are paid within 30 days." in paragraphs
    assert "Shipping is not free." in paragraphs
    assert "Returns need a receipt" in paragraphs
    assert "and the original box." in paragraphs
    assert not any("Gift cards" in p for p in paragraphs)


def test_the_nested_table_text_is_there_and_other_parts_are_untouched() -> None:
    accepted, _ = resolve_tracked_changes(DOCX, "accept")
    assert "Refund in 5 days" in docx_text(_part(accepted, "word/document.xml")).words
    assert _part(accepted, "word/styles.xml") == _part(DOCX, "word/styles.xml")
    with zipfile.ZipFile(io.BytesIO(accepted)) as archive:
        assert set(archive.namelist()) == set(zipfile.ZipFile(io.BytesIO(DOCX)).namelist())


def test_a_file_without_changes_comes_back_unchanged() -> None:
    once, _ = resolve_tracked_changes(DOCX, "accept")
    twice, counts = resolve_tracked_changes(once, "accept")
    assert twice == once and not any(counts.values())


def test_deleted_and_inserted_table_rows() -> None:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    mark = 'w:id="1" w:author="R" w:date="2026-12-01T00:00:00Z"'

    def row(text: str, change: str = "") -> str:
        props = f"<w:trPr><w:{change} {mark}/></w:trPr>" if change else ""
        return f"<w:tr>{props}<w:tc><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc></w:tr>"

    body = f"<w:tbl>{row('kept')}{row('old', 'del')}{row('new', 'ins')}</w:tbl>"
    document = f'<w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document)
    accepted, counts = resolve_tracked_changes(buffer.getvalue(), "accept")
    assert _paragraphs(accepted) == ["kept", "new"] and counts["rows"] == 2
    rejected, _ = resolve_tracked_changes(buffer.getvalue(), "reject")
    assert _paragraphs(rejected) == ["kept", "old"]


def test_a_document_with_a_doctype_is_refused() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY a "b">]><x/>')
    with pytest.raises(ValueError, match="doctype"):
        resolve_tracked_changes(buffer.getvalue(), "accept")


def _one_paragraph(runs: str) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document = f'<w:document xmlns:w="{w}"><w:body><w:p>{runs}</w:p></w:body></w:document>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def test_a_deletion_inside_an_insertion() -> None:
    """Text one reviewer added and another deleted (found in a real BRD)."""
    mark = 'w:id="1" w:author="R" w:date="2026-12-01T00:00:00Z"'
    data = _one_paragraph(
        "<w:r><w:t xml:space='preserve'>Price </w:t></w:r>"
        f"<w:ins {mark}><w:r><w:t xml:space='preserve'>is set </w:t></w:r>"
        f"<w:del {mark}><w:r><w:delText>[TBC]</w:delText></w:r></w:del></w:ins>"
        "<w:r><w:t>later.</w:t></w:r>"
    )
    assert _paragraphs(resolve_tracked_changes(data, "accept")[0]) == ["Price is set later."]
    assert _paragraphs(resolve_tracked_changes(data, "reject")[0]) == ["Price later."]
