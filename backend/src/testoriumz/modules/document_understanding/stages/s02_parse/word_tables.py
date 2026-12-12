"""Tables two or more levels deep in a Word file, read from its XML (decision 0016, P4).

Docling reads a table inside a table cell, but drops a table inside that one. These rows
fill the gap: for each table one level deep, in document order, the rows of the tables
inside each of its rows. Only the Word file format is used here.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterator

from testoriumz.modules.document_understanding.stages.s02_parse.text import CELL_JOIN
from testoriumz.modules.document_understanding.stages.s02_parse.tracked_changes import (
    W,
    parse_part,
)

_TBL, _TR, _TC, _P, _T = f"{W}tbl", f"{W}tr", f"{W}tc", f"{W}p", f"{W}t"


def _find(element: ET.Element, tag: str) -> Iterator[ET.Element]:
    """Elements with `tag` below `element`, not looking inside them or inside another
    table: so wrappers such as content controls are crossed, nested tables are not."""
    for child in element:
        if child.tag == tag:
            yield child
        elif child.tag != _TBL:
            yield from _find(child, tag)


def _cell_text(cell: ET.Element) -> str:
    paragraphs = ("".join(t.text or "" for t in p.iter(_T)) for p in _find(cell, _P))
    return " ".join(" ".join(paragraphs).split())


def _rows(table: ET.Element) -> list[str]:
    """Each row's cells joined by " | ", each followed by the rows of tables inside it."""
    rows: list[str] = []
    for row in _find(table, _TR):
        cells = list(_find(row, _TC))
        texts = [_cell_text(cell) for cell in cells]
        if any(texts):
            rows.append(CELL_JOIN.join(texts))
        for cell in cells:
            for inner in _find(cell, _TBL):
                rows.extend(_rows(inner))
    return rows


def deep_table_rows(xml: bytes) -> list[dict[int, list[str]]]:
    root, _ = parse_part(xml)
    found: list[dict[int, list[str]]] = []
    for body in root.iter(f"{W}body"):
        for top in _find(body, _TBL):
            for row in _find(top, _TR):
                for cell in _find(row, _TC):
                    for nested in _find(cell, _TBL):
                        entry: dict[int, list[str]] = {}
                        for index, nested_row in enumerate(_find(nested, _TR)):
                            deeper = [
                                line
                                for nested_cell in _find(nested_row, _TC)
                                for inner in _find(nested_cell, _TBL)
                                for line in _rows(inner)
                            ]
                            if deeper:
                                entry[index] = deeper
                        found.append(entry)
    return found
