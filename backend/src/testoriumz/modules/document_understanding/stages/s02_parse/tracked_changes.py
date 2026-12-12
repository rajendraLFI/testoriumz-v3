"""Word tracked changes, resolved before reading (decision 0016, P4).

Code writes a temporary copy of the DOCX with every tracked change accepted (or rejected,
with the setting `parse_tracked_changes`); the stored file never changes. Only the Word
file format is used here: element names of WordprocessingML, never document content.

- accept: insertions and moves kept, deletions removed, deleted paragraph marks joined,
  deleted rows removed;
- reject: the text before review: insertions removed, deletions kept, inserted paragraph
  marks joined, inserted rows removed.

Formatting changes (`*PrChange`) are dropped in both modes: they hold no text.
"""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET  # parse_part refuses a DTD, so no entities are read
import zipfile
from dataclasses import dataclass
from typing import Literal

Mode = Literal["accept", "reject"]

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC_IGNORABLE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable"
DOCUMENT_PART = "word/document.xml"

_INS, _DEL = f"{W}ins", f"{W}del"
_MOVE_TO, _MOVE_FROM = f"{W}moveTo", f"{W}moveFrom"
_RANGE_MARKS = {
    f"{W}{name}"
    for name in ("moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd")
}
_PROPERTY_CHANGES = {
    f"{W}{name}"
    for name in (
        "rPrChange",
        "pPrChange",
        "sectPrChange",
        "tblPrChange",
        "trPrChange",
        "tcPrChange",
        "tblGridChange",
        "numberingChange",
    )
}
_DELETED_TEXT = {f"{W}delText": f"{W}t", f"{W}delInstrText": f"{W}instrText"}
_P, _PPR, _RPR, _TR, _TRPR = f"{W}p", f"{W}pPr", f"{W}rPr", f"{W}tr", f"{W}trPr"
_T = f"{W}t"


@dataclass(frozen=True)
class DocxText:
    paragraphs: list[str]  # every paragraph with text, tables included, in order

    @property
    def words(self) -> str:
        return "\n".join(self.paragraphs)


def parse_part(xml: bytes) -> tuple[ET.Element, dict[str, str]]:
    """The root and the namespace prefixes the part declares. A DTD is refused: Word never
    writes one, and refusing it rules out entity tricks."""
    if b"<!DOCTYPE" in xml[:4096].upper():
        raise ValueError("The Word file has a doctype; Word files never do")
    prefixes: dict[str, str] = {}
    root: ET.Element | None = None
    for event, value in ET.iterparse(io.BytesIO(xml), events=("start-ns", "end")):  # noqa: S314
        if event == "start-ns":
            prefix, uri = value
            prefixes.setdefault(prefix, uri)
        else:
            root = value
    if root is None:
        raise ValueError("The Word document part is empty")
    return root, prefixes


def docx_text(xml: bytes) -> DocxText:
    """The text of a document part, paragraph by paragraph (for the text-kept check)."""
    root, _ = parse_part(xml)
    paragraphs = []
    for paragraph in root.iter(_P):
        text = "".join(t.text or "" for t in paragraph.iter(_T))
        if text.strip():
            paragraphs.append(text)
    return DocxText(paragraphs)


def _parents(root: ET.Element) -> dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in parent}


def _unwrap(parent: ET.Element, element: ET.Element) -> None:
    index = list(parent).index(element)
    parent.remove(element)
    for offset, child in enumerate(list(element)):
        parent.insert(index + offset, child)


def _mark(container: ET.Element | None, tag: str) -> ET.Element | None:
    return None if container is None else container.find(tag)


def _resolve(root: ET.Element, mode: Mode) -> dict[str, int]:
    counts = dict.fromkeys(
        ("insertions", "deletions", "moves", "paragraph_marks", "property_changes", "rows"), 0
    )
    keep, drop = (_INS, _DEL) if mode == "accept" else (_DEL, _INS)
    keep_move, drop_move = (_MOVE_TO, _MOVE_FROM) if mode == "accept" else (_MOVE_FROM, _MOVE_TO)

    # Rows first: a removed row takes its runs with it.
    parents = _parents(root)
    for row in list(root.iter(_TR)):
        props = row.find(_TRPR)
        for tag in (_INS, _DEL):
            marker = _mark(props, tag)
            if marker is None or props is None:
                continue
            counts["rows"] += 1
            if tag == drop:
                parents[row].remove(row)
            else:
                props.remove(marker)

    # Paragraph marks: a dropped mark joins its paragraph to the next one, which keeps
    # its own properties (as Word does).
    parents = _parents(root)
    for paragraph in list(root.iter(_P)):
        run_props = _mark(paragraph.find(_PPR), _RPR)
        for tag in (_INS, _DEL):
            marker = _mark(run_props, tag)
            if marker is None or run_props is None:
                continue
            counts["paragraph_marks"] += 1
            run_props.remove(marker)
            parent = parents.get(paragraph)
            if tag != drop or parent is None:
                continue
            siblings = list(parent)
            index = siblings.index(paragraph)
            following = siblings[index + 1] if index + 1 < len(siblings) else None
            if following is None or following.tag != _P:
                continue
            content = [child for child in paragraph if child.tag != _PPR]
            start = 1 if following.find(_PPR) is not None else 0
            for offset, child in enumerate(content):
                following.insert(start + offset, child)
            parent.remove(paragraph)
            parents = _parents(root)

    # Runs: kept changes are unwrapped, dropped ones removed with their text. Innermost
    # first (reverse document order), so a change inside a change is resolved while its
    # parent is still in the tree.
    parents = _parents(root)
    for element in reversed(list(root.iter())):
        parent = parents.get(element)
        if parent is None:
            continue
        tag = element.tag
        if tag in (keep, drop):
            counts["insertions" if tag == _INS else "deletions"] += 1
        elif tag in (keep_move, drop_move):
            counts["moves"] += 1
        elif tag in _PROPERTY_CHANGES:
            counts["property_changes"] += 1
            parent.remove(element)
            continue
        elif tag in _RANGE_MARKS:
            parent.remove(element)
            continue
        else:
            continue
        if tag in (drop, drop_move):
            parent.remove(element)
        else:
            _unwrap(parent, element)
    if counts["moves"]:
        counts["moves"] //= 2  # a move is a "from" and a "to"

    # Deleted text that is kept (reject mode) becomes ordinary text.
    for element in root.iter():
        if element.tag in _DELETED_TEXT:
            element.tag = _DELETED_TEXT[element.tag]
    return counts


def resolve_tracked_changes(docx: bytes, mode: Mode) -> tuple[bytes, dict[str, int]]:
    """A copy of the DOCX with its tracked changes resolved, and how many there were.
    A file without changes comes back as the same bytes."""
    with zipfile.ZipFile(io.BytesIO(docx)) as archive:
        parts = {info.filename: (info, archive.read(info)) for info in archive.infolist()}
    if DOCUMENT_PART not in parts:
        raise ValueError("Not a Word document: word/document.xml is missing")
    _, xml = parts[DOCUMENT_PART]
    root, prefixes = parse_part(xml)
    counts = _resolve(root, mode)
    if not any(counts.values()):
        return docx, counts
    for prefix, uri in prefixes.items():
        ET.register_namespace(prefix, uri)
    # Prefixes no longer used are not written, so their compatibility list goes too.
    root.attrib.pop(MC_IGNORABLE, None)
    new_xml = ET.tostring(root, encoding="UTF-8", xml_declaration=True)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
        for name, (part_info, data) in parts.items():
            out.writestr(part_info, new_xml if name == DOCUMENT_PART else data)
    return buffer.getvalue(), counts
