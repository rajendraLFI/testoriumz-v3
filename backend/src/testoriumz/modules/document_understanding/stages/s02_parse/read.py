"""From a stored file to blocks, status and warnings (Task 3a.3; decision 0016, P4, P6).

`read_file` picks the reader: ours for TXT and CSV, Docling for the rest (imported only
when needed, so this module loads in every image). `read_document` then builds the
blocks, runs the text-kept check and the quarantine check.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Literal

from testoriumz.modules.document_understanding.stages.s02_parse.blocks import (
    Block,
    RawItem,
    build_blocks,
    parse_status,
)
from testoriumz.modules.document_understanding.stages.s02_parse.coverage import text_kept
from testoriumz.modules.document_understanding.stages.s02_parse.text import read_csv, read_txt
from testoriumz.modules.documents.filetypes import decode_text
from testoriumz.modules.documents.quarantine import quarantine_reasons

if TYPE_CHECKING:
    from testoriumz.config import Settings

# How much of the lost text is kept on the version, for a person to look at.
MAX_LOST_PASSAGES = 20
MAX_PASSAGE_CHARS = 300


@dataclass(frozen=True)
class ReadOptions:
    ocr_page_limit: int
    ocr_languages: tuple[str, ...]
    tracked_changes: Literal["accept", "reject"]
    text_kept_min: float
    models_path: str | None
    time_limit_seconds: float

    @classmethod
    def from_settings(cls, settings: Settings) -> ReadOptions:
        return cls(
            ocr_page_limit=settings.parse_ocr_page_limit,
            ocr_languages=tuple(settings.parse_ocr_languages),
            tracked_changes=settings.parse_tracked_changes,
            text_kept_min=settings.parse_text_kept_min,
            models_path=settings.parse_models_path,
            time_limit_seconds=settings.parse_time_limit_seconds,
        )


@dataclass(frozen=True)
class Reading:
    """What a reader returns."""

    items: list[RawItem]
    source_text: str  # the file's own words, for the text-kept check
    pages: int | None
    parser: dict[str, Any]  # name, versions, settings, counts, warnings
    ocr_pages: tuple[int, ...] = ()  # pages read by OCR
    ocr_pages_needed: int = 0  # pages with no text layer


@dataclass(frozen=True)
class ReadResult:
    blocks: list[Block]
    text: str
    pages: int | None
    parse_status: Literal["parsed", "requires_review"]
    parser: dict[str, Any]
    quarantine_reasons: list[str] = field(default_factory=list)


Reader = Callable[[str, bytes, ReadOptions], Reading]


def _text(data: bytes) -> str:
    text = decode_text(data)
    if text is None:  # the upload check makes this rare: the file changed type?
        raise ValueError("The file is not UTF-8 or UTF-16 text")
    return text


def read_file(type_key: str, data: bytes, options: ReadOptions) -> Reading:
    if type_key == "txt":
        text = _text(data)
        return Reading(read_txt(text), text, None, {"name": "text", "warnings": []})
    if type_key == "csv":
        text = _text(data)
        return Reading(read_csv(text), text, None, {"name": "csv", "warnings": []})
    from testoriumz.modules.document_understanding.stages.s02_parse import docling_reader

    return docling_reader.read(type_key, data, options)


def _flag_ocr(items: list[RawItem], pages: tuple[int, ...]) -> list[RawItem]:
    if not pages:
        return items
    return [
        replace(item, flags=(*item.flags, "ocr")) if item.page in pages else item for item in items
    ]


def read_document(
    type_key: str, data: bytes, options: ReadOptions, reader: Reader = read_file
) -> ReadResult:
    reading = reader(type_key, data, options)
    blocks, text = build_blocks(_flag_ocr(reading.items, reading.ocr_pages))
    kept = text_kept(reading.source_text, text)
    warnings = [str(w) for w in reading.parser.get("warnings", [])]
    if kept.ratio < options.text_kept_min:
        warnings.append("parser_text_lost")
    status = parse_status(
        ocr_pages_needed=reading.ocr_pages_needed, ocr_page_limit=options.ocr_page_limit
    )
    if not blocks:
        warnings.append("no_text")
        status = "requires_review"
    parser = {
        **reading.parser,
        "warnings": warnings,
        "text_kept": round(kept.ratio, 4),
        "text_lost": [p[:MAX_PASSAGE_CHARS] for p in kept.missing[:MAX_LOST_PASSAGES]],
        "ocr_pages": list(reading.ocr_pages),
        "blocks": len(blocks),
    }
    return ReadResult(blocks, text, reading.pages, status, parser, quarantine_reasons(text))
