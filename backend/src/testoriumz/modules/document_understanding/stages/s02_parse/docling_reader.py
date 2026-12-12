"""Docling's readers for PDF, DOCX, XLSX and Markdown (decision 0016, P4). Only the parse
image has Docling; `read.py` imports this module when it needs it.

Docling runs locally: models from `parse_models_path` (built into the image), remote
services off. Its output shape is used only here, turned into our `RawItem`s:

- headings: the document title is level 0, section headings keep their level;
- a table becomes one `table` block per row, cells joined by " | "; a table inside a
  table cell gives its own rows, flagged `nested_table`; cell text is never repeated;
- text inside a picture is kept, flagged `from_figure`; captions are flagged `caption`;
- a paragraph Docling splits around a link is joined again.

PDF: read once without OCR; pages with no text are counted. More than
`parse_ocr_page_limit` → the version needs review and keeps the text-layer pages; else
the file is read again with Tesseract for those pages.
"""

from __future__ import annotations

import importlib.metadata
import io
import re
import shutil
import subprocess  # only `tesseract --version`; no input from documents
import zipfile
from dataclasses import dataclass, field
from typing import Any

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import (
    DocItemLabel,
    GroupItem,
    GroupLabel,
    ListItem,
    PictureItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
    TitleItem,
)
from docling_core.types.io import DocumentStream

from testoriumz.modules.document_understanding.stages.s02_parse.blocks import RawItem
from testoriumz.modules.document_understanding.stages.s02_parse.read import Reading, ReadOptions
from testoriumz.modules.document_understanding.stages.s02_parse.text import CELL_JOIN
from testoriumz.modules.document_understanding.stages.s02_parse.tracked_changes import (
    DOCUMENT_PART,
    docx_text,
    resolve_tracked_changes,
)
from testoriumz.modules.document_understanding.stages.s02_parse.word_tables import (
    deep_table_rows,
)

FORMATS = {"pdf": InputFormat.PDF, "docx": InputFormat.DOCX, "xlsx": InputFormat.XLSX}
FORMATS["md"] = InputFormat.MD
SUFFIX = {"pdf": ".pdf", "docx": ".docx", "xlsx": ".xlsx", "md": ".md"}
# A Markdown link or image keeps its text; the address is not document text.
_MD_TARGET = re.compile(r"\]\([^)]*\)")
_CAPTION_LABELS = {DocItemLabel.CAPTION}
_FOOTNOTE_LABELS = {DocItemLabel.FOOTNOTE}


def _versions() -> dict[str, str]:
    names = ("docling", "docling-core", "docling-ibm-models")
    found = {name: importlib.metadata.version(name) for name in names}
    tesseract = shutil.which("tesseract")
    if tesseract:
        result = subprocess.run(  # noqa: S603
            [tesseract, "--version"], capture_output=True, text=True, timeout=10, check=False
        )
        first = (result.stdout or result.stderr).splitlines()
        found["tesseract"] = first[0].removeprefix("tesseract ").strip() if first else "unknown"
    return found


def _converter(options: ReadOptions, *, ocr: bool) -> DocumentConverter:
    pdf = PdfPipelineOptions(
        artifacts_path=options.models_path,
        enable_remote_services=False,
        do_table_structure=True,
        do_ocr=ocr,
        ocr_options=TesseractCliOcrOptions(lang=list(options.ocr_languages)),
        document_timeout=options.time_limit_seconds,
    )
    return DocumentConverter(
        allowed_formats=list(FORMATS.values()),
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pdf)},
    )


def _convert(type_key: str, data: bytes, options: ReadOptions, *, ocr: bool = False) -> Any:
    stream = DocumentStream(name=f"document{SUFFIX[type_key]}", stream=io.BytesIO(data))
    return _converter(options, ocr=ocr).convert(stream).document


# ---- Docling document → raw items ----------------------------------------------------------


def _page(item: Any) -> int | None:
    prov = getattr(item, "prov", None)
    return int(prov[0].page_no) if prov else None


def _ancestors(doc: Any, item: Any) -> list[Any]:
    found = []
    parent = item.parent
    while parent is not None:
        node = parent.resolve(doc)
        found.append(node)
        parent = node.parent
    return found


def _row_cells(row: list[Any]) -> list[Any]:
    """The row's cells once each: a merged cell repeats in every row and column it spans."""
    seen: set[tuple[int, int]] = set()
    cells = []
    for cell in row:
        key = (cell.start_row_offset_idx, cell.start_col_offset_idx)
        if key not in seen:
            seen.add(key)
            cells.append(cell)
    return cells


@dataclass
class _Tables:
    """What writing tables needs: the output, the counts, and the deeper rows from the
    Word XML for each table one level deep (`deep`, in document order)."""

    items: list[RawItem]
    counts: dict[str, int]
    deep: list[dict[int, list[str]]] | None
    emitted: set[str] = field(default_factory=set)
    one_deep: int = 0


def _emit_table(doc: Any, table: Any, page: int | None, state: _Tables, depth: int) -> None:
    """One block per row. A table inside a cell follows the row that holds it, so the
    blocks keep the document's reading order."""
    state.emitted.add(table.self_ref)
    state.counts["nested_tables" if depth else "tables"] += 1
    deeper: dict[int, list[str]] = {}
    if depth == 1:
        if state.deep is not None and state.one_deep < len(state.deep):
            deeper = state.deep[state.one_deep]
        state.one_deep += 1
    caption = table.caption_text(doc)
    if caption:
        state.items.append(RawItem("paragraph", caption, page, flags=("caption",)))
    flags = ("nested_table",) if depth else ()
    for index, row in enumerate(table.data.grid):
        cells = _row_cells(row)
        texts = [" ".join(cell.text.split()) for cell in cells]
        if any(texts):
            state.items.append(RawItem("table", CELL_JOIN.join(texts), page, flags=flags))
        before = len(state.emitted)
        for cell in cells:
            ref = getattr(cell, "ref", None)  # a cell with more than text in it
            if ref is None:
                continue
            for child, _ in doc.iterate_items(root=ref.resolve(doc), with_groups=False):
                if isinstance(child, TableItem) and child.self_ref not in state.emitted:
                    _emit_table(doc, child, _page(child) or page, state, depth + 1)
        if len(state.emitted) > before:
            continue  # Docling read the deeper tables of this row itself
        for line in deeper.get(index, []):
            state.counts["deep_table_rows"] += 1
            state.items.append(RawItem("table", line, page, flags=("nested_table",)))


def _table_depth(doc: Any, item: Any) -> int:
    return sum(isinstance(a, TableItem) for a in _ancestors(doc, item))


def _join_inline(parts: list[str]) -> str:
    text = ""
    for part in parts:
        if text and not text[-1].isspace() and part and part[0].isalnum():
            text += " "
        text += part
    return text.strip()


def to_raw_items(
    doc: Any, deep: list[dict[int, list[str]]] | None = None
) -> tuple[list[RawItem], dict[str, int]]:
    """`deep`: rows of tables two or more levels deep (Word only, `word_tables.py`)."""
    items: list[RawItem] = []
    counts = {
        "tables": 0,
        "nested_tables": 0,
        "deep_table_rows": 0,
        "figure_texts": 0,
        "skipped": 0,
        "nested_tables_unmatched": 0,
    }
    if deep is not None:
        one_deep = sum(
            1
            for item, _ in doc.iterate_items()
            if isinstance(item, TableItem) and _table_depth(doc, item) == 1
        )
        if one_deep != len(deep):  # cannot tell which rows go where: add none
            counts["nested_tables_unmatched"] = 1
            deep = None
    tables = _Tables(items, counts, deep)
    captions: set[str] = set()
    inline_parent: str | None = None
    inline_parts: list[str] = []
    inline_page: int | None = None

    def flush() -> None:
        nonlocal inline_parent, inline_parts
        if inline_parts:
            items.append(RawItem("paragraph", _join_inline(inline_parts), inline_page))
        inline_parent, inline_parts = None, []

    for item, _depth in doc.iterate_items():
        ancestors = _ancestors(doc, item)
        in_table = any(isinstance(a, TableItem) for a in ancestors)
        in_picture = any(isinstance(a, PictureItem) for a in ancestors)
        page = _page(item)
        parent = item.parent.resolve(doc) if item.parent is not None else None
        if (
            isinstance(item, TextItem)
            and isinstance(parent, GroupItem)
            and parent.label == GroupLabel.INLINE
            and not in_table
        ):
            if inline_parent != parent.self_ref:
                flush()
                inline_parent, inline_page = parent.self_ref, page
            inline_parts.append(item.text)
            continue
        flush()

        if isinstance(item, TableItem):
            for caption in item.captions:
                captions.add(caption.cref)
            if item.self_ref not in tables.emitted:  # nested ones go with their row
                _emit_table(doc, item, page, tables, _table_depth(doc, item))
            continue
        if in_table:
            continue  # the cell text is in the table's rows
        if isinstance(item, PictureItem):
            for caption in item.captions:
                captions.add(caption.cref)
            caption_text = item.caption_text(doc)
            if caption_text:
                items.append(RawItem("image", caption_text, page, flags=("caption",)))
            continue
        if not isinstance(item, TextItem) or not item.text.strip():
            if not isinstance(item, TextItem):
                counts["skipped"] += 1
            continue
        if item.self_ref in captions:
            continue
        if isinstance(item, TitleItem):
            items.append(RawItem("heading", item.text, page, level=0))
        elif isinstance(item, SectionHeaderItem):
            items.append(RawItem("heading", item.text, page, level=max(1, int(item.level))))
        elif isinstance(item, ListItem):
            marker = item.marker.strip() if item.enumerated and item.marker else ""
            text = f"{marker} {item.text}" if marker else item.text
            items.append(RawItem("list_item", text, page))
        elif in_picture:
            counts["figure_texts"] += 1
            items.append(RawItem("paragraph", item.text, page, flags=("from_figure",)))
        elif item.label in _CAPTION_LABELS:
            items.append(RawItem("paragraph", item.text, page, flags=("caption",)))
        elif item.label in _FOOTNOTE_LABELS:
            items.append(RawItem("paragraph", item.text, page, flags=("footnote",)))
        else:
            items.append(RawItem("paragraph", item.text, page))
    flush()
    return items, counts


# ---- the readers -----------------------------------------------------------------------------


def _xlsx_text(data: bytes) -> str:
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        return "\n".join(
            " ".join(str(value) for value in row if value is not None)
            for sheet in book.worksheets
            for row in sheet.iter_rows(values_only=True)
        )
    finally:
        book.close()


def _pages_with_text(items: list[RawItem]) -> set[int]:
    return {item.page for item in items if item.page is not None and item.text.strip()}


def _read_pdf(data: bytes, options: ReadOptions, parser: dict[str, Any]) -> Reading:
    doc = _convert("pdf", data, options)
    items, counts = to_raw_items(doc)
    pages = int(doc.num_pages())
    without_text = sorted(set(range(1, pages + 1)) - _pages_with_text(items))
    parser["counts"] = counts
    if not without_text:
        return Reading(items, doc.export_to_text(), pages, parser)
    if len(without_text) > options.ocr_page_limit:
        parser["warnings"].append("ocr_limit_exceeded")
        return Reading(
            items, doc.export_to_text(), pages, parser, ocr_pages_needed=len(without_text)
        )
    doc = _convert("pdf", data, options, ocr=True)
    items, counts = to_raw_items(doc)
    parser["counts"] = counts
    parser["warnings"].append("ocr_used")
    return Reading(
        items,
        doc.export_to_text(),
        pages,
        parser,
        ocr_pages=tuple(without_text),
        ocr_pages_needed=len(without_text),
    )


def read(type_key: str, data: bytes, options: ReadOptions) -> Reading:
    parser: dict[str, Any] = {
        "name": "docling",
        "versions": _versions(),
        "settings": {
            "ocr_languages": list(options.ocr_languages),
            "ocr_page_limit": options.ocr_page_limit,
            "tracked_changes": options.tracked_changes,
        },
        "warnings": [],
    }
    if type_key == "pdf":
        # The text-kept source for a PDF is Docling's own text export (there is no other
        # reader of the text layer in the image): it checks our conversion of it.
        parser["text_kept_source"] = "docling"
        return _read_pdf(data, options, parser)
    deep: list[dict[int, list[str]]] | None = None
    if type_key == "docx":
        data, changes = resolve_tracked_changes(data, options.tracked_changes)
        parser["tracked_changes"] = changes
        if any(changes.values()):
            parser["warnings"].append(f"tracked_changes_{options.tracked_changes}ed")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            xml = archive.read(DOCUMENT_PART)
        source = docx_text(xml).words
        deep = deep_table_rows(xml)
    elif type_key == "xlsx":
        source = _xlsx_text(data)
    elif type_key == "md":
        source = _MD_TARGET.sub("]", data.decode("utf-8-sig", errors="replace"))
    else:
        raise ValueError(f"No Docling reader for {type_key}")
    items, counts = to_raw_items(_convert(type_key, data, options), deep)
    parser["counts"] = counts
    if counts["nested_tables_unmatched"]:
        parser["warnings"].append("nested_tables_unmatched")
    return Reading(items, source, None, parser)
