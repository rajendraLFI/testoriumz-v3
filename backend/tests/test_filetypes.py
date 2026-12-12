"""Accepted types, checked from the content (decision 0016, P2)."""

import io
import zipfile

import pytest

from testoriumz.modules.documents.filetypes import (
    ALL_TYPES,
    FileCheck,
    check_file,
    decode_text,
    type_for_name,
)

ACCEPTED = ("pdf", "docx", "xlsx", "csv", "md", "txt")


def _zip(parts: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


DOCX = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w/>"})
XLSX = _zip({"[Content_Types].xml": b"<x/>", "xl/workbook.xml": b"<w/>"})


def _check(name: str, data: bytes, accepted: tuple[str, ...] = ACCEPTED) -> FileCheck:
    return check_file(name, data, accepted, zip_max_unpacked=10_000, zip_max_parts=10)


def test_every_type_has_an_extension_a_media_type_and_a_label() -> None:
    assert {t.key for t in ALL_TYPES} == set(ACCEPTED)
    assert all(t.extensions and t.media_type and t.label for t in ALL_TYPES)
    pdf, md = type_for_name("Shop BRD.PDF"), type_for_name("notes.markdown")
    assert pdf is not None and pdf.key == "pdf"
    assert md is not None and md.key == "md"
    assert type_for_name("old.doc") is None
    assert type_for_name("noextension") is None


@pytest.mark.parametrize(
    ("name", "data", "key"),
    [
        ("a.pdf", b"%PDF-1.7\n...", "pdf"),
        ("a.pdf", b"\n\n  %PDF-1.4 junk before the header", "pdf"),
        ("a.docx", DOCX, "docx"),
        ("a.xlsx", XLSX, "xlsx"),
        ("a.csv", b"id,name\n1,Shop\n", "csv"),
        ("a.md", "# Title\n\nText é".encode(), "md"),
        ("a.txt", "\ufeffWith a BOM".encode(), "txt"),
        ("a.txt", "UTF-16 text".encode("utf-16"), "txt"),
    ],
)
def test_good_files_pass(name: str, data: bytes, key: str) -> None:
    result = _check(name, data)
    assert result.problem is None
    assert result.type is not None and result.type.key == key


@pytest.mark.parametrize(
    ("name", "data", "problem"),
    [
        ("setup.exe", b"MZ...", "unsupported_type"),
        ("old.doc", b"\xd0\xcf\x11\xe0", "unsupported_type"),
        ("old.xls", b"\xd0\xcf\x11\xe0", "unsupported_type"),
        ("fake.pdf", b"MZ this is a program", "type_mismatch"),
        ("fake.docx", b"%PDF-1.7", "type_mismatch"),
        ("sheet.docx", XLSX, "type_mismatch"),
        ("doc.xlsx", DOCX, "type_mismatch"),
        ("binary.txt", b"abc\x00def", "type_mismatch"),
        ("latin1.txt", "caf\xe9".encode("latin-1"), "type_mismatch"),
        ("empty.pdf", b"", "empty_file"),
    ],
)
def test_bad_files_are_refused(name: str, data: bytes, problem: str) -> None:
    assert _check(name, data).problem == problem


def test_a_type_not_in_the_settings_list_is_refused() -> None:
    assert _check("a.csv", b"a,b\n", accepted=("pdf",)).problem == "unsupported_type"


def test_zip_bombs_are_refused_before_reading() -> None:
    big = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"0" * 20_000})
    assert _check("big.docx", big).problem == "zip_too_large"
    many = _zip(
        {"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w/>"}
        | {f"part{i}.xml": b"x" for i in range(20)}
    )
    assert _check("many.docx", many).problem == "zip_too_many_parts"


def test_text_is_decoded_from_utf8_or_a_bom() -> None:
    assert decode_text("héllo".encode()) == "héllo"
    assert decode_text("\ufeffhi".encode()) == "hi"
    assert decode_text("hi".encode("utf-16")) == "hi"
    assert decode_text(b"bad \xe9 byte") is None
