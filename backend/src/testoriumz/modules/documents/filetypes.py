"""Accepted file types, checked from the content and not only the name (decision 0016, P2).

These are format rules (file signatures and Office package parts). Which of these types
an installation accepts, and the size limits, are settings.
"""

import io
import zipfile
from dataclasses import dataclass
from typing import Literal

Signature = Literal["pdf", "docx", "xlsx", "text"]


@dataclass(frozen=True)
class FileType:
    key: str
    label: str
    extensions: tuple[str, ...]
    media_type: str
    signature: Signature


ALL_TYPES: tuple[FileType, ...] = (
    FileType("pdf", "PDF document", (".pdf",), "application/pdf", "pdf"),
    FileType(
        "docx",
        "Word document",
        (".docx",),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "docx",
    ),
    FileType(
        "xlsx",
        "Excel workbook",
        (".xlsx",),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xlsx",
    ),
    FileType("csv", "CSV table", (".csv",), "text/csv", "text"),
    FileType("md", "Markdown text", (".md", ".markdown"), "text/markdown", "text"),
    FileType("txt", "Plain text", (".txt",), "text/plain", "text"),
)

Problem = Literal[
    "empty_file", "unsupported_type", "type_mismatch", "zip_too_large", "zip_too_many_parts"
]

# The main part each Office package must hold.
_OFFICE_PART = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml"}
_PDF_HEADER = b"%PDF-"
_PDF_HEADER_WINDOW = 1024  # the PDF format allows bytes before the header


@dataclass(frozen=True)
class FileCheck:
    type: FileType | None
    problem: Problem | None = None


def type_for_name(name: str) -> FileType | None:
    lowered = name.strip().casefold()
    for file_type in ALL_TYPES:
        if lowered.endswith(file_type.extensions):
            return file_type
    return None


def decode_text(data: bytes) -> str | None:
    """UTF-8 (with or without a byte order mark) or UTF-16 with a mark; else None."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        return None
    return None if "\x00" in text else text


def _check_zip(data: bytes, part: str, max_unpacked: int, max_parts: int) -> Problem | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile:
        return "type_mismatch"
    if len(entries) > max_parts:
        return "zip_too_many_parts"
    if sum(entry.file_size for entry in entries) > max_unpacked:
        return "zip_too_large"
    if part not in {entry.filename for entry in entries}:
        return "type_mismatch"
    return None


def check_file(
    name: str,
    data: bytes,
    accepted: tuple[str, ...],
    *,
    zip_max_unpacked: int,
    zip_max_parts: int,
) -> FileCheck:
    file_type = type_for_name(name)
    if file_type is None or file_type.key not in accepted:
        return FileCheck(None, "unsupported_type")
    if not data:
        return FileCheck(file_type, "empty_file")
    problem: Problem | None = None
    match file_type.signature:
        case "pdf":
            if _PDF_HEADER not in data[:_PDF_HEADER_WINDOW]:
                problem = "type_mismatch"
        case "docx" | "xlsx":
            problem = _check_zip(
                data, _OFFICE_PART[file_type.signature], zip_max_unpacked, zip_max_parts
            )
        case "text":
            if decode_text(data) is None:
                problem = "type_mismatch"
    return FileCheck(file_type, problem)
