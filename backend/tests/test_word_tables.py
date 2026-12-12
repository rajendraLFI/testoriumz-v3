"""Tables two or more levels deep, read from the Word XML (decision 0016, P4). Docling
reads a table inside a table cell, but not one inside that; these rows fill the gap."""

import io
import zipfile
from pathlib import Path

from testoriumz.modules.document_understanding.stages.s02_parse.tracked_changes import (
    DOCUMENT_PART,
    resolve_tracked_changes,
)
from testoriumz.modules.document_understanding.stages.s02_parse.word_tables import (
    deep_table_rows,
)

FIXTURES = Path(__file__).parent / "fixtures" / "documents"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _xml(data: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(DOCUMENT_PART)


def test_the_fixture_has_one_table_two_deep() -> None:
    accepted, _ = resolve_tracked_changes((FIXTURES / "refunds.docx").read_bytes(), "accept")
    # One entry per table one level deep, in document order: row index → deeper rows.
    assert deep_table_rows(_xml(accepted)) == [{2: ["Online | Never", "In store | Store credit"]}]


def _cell(content: str) -> str:
    return f"<w:tc>{content}</w:tc>"


def _p(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def _tbl(*rows: list[str]) -> str:
    return "<w:tbl>" + "".join("<w:tr>" + "".join(r) + "</w:tr>" for r in rows) + "</w:tbl>"


def test_three_deep_rows_follow_their_row_and_content_controls_are_crossed() -> None:
    three = _tbl([_cell(_p("x")), _cell(_p("y"))])
    two = _tbl([_cell(_p("a")), _cell(_p("b") + three)], [_cell(_p("c")), _cell(_p("d"))])
    # A content control (w:sdt) around a cell must not hide it.
    one = _tbl(
        [_cell(_p("top")), f"<w:sdt><w:sdtContent>{_cell(two)}</w:sdtContent></w:sdt>"],
        [_cell(_p("plain")), _cell(_p("row"))],
    )
    outer = _tbl([_cell(one)])
    other = _tbl([_cell(_tbl([_cell(_p("no deeper"))]))])
    body = f'<w:document xmlns:w="{W}"><w:body>{outer}{other}</w:body></w:document>'
    assert deep_table_rows(body.encode()) == [
        {0: ["a | b", "x | y", "c | d"]},
        {},
    ]


def test_a_document_with_no_nested_tables() -> None:
    body = f'<w:document xmlns:w="{W}"><w:body>{_tbl([_cell(_p("a"))])}</w:body></w:document>'
    assert deep_table_rows(body.encode()) == []
