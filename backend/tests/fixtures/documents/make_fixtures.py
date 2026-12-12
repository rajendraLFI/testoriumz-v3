"""Makes the made-up documents the parser tests read (Task 3a.3; decision 0016, P8).

Run it in the parse image, which has openpyxl and Pillow:
    python tests/fixtures/documents/make_fixtures.py
The files are committed; run it again only to change them, then update the expected
blocks (`*.expected.json`). No customer document is ever committed (decision 0002).
"""

import io
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).parent
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
FIXED_TIME = (2026, 12, 12, 0, 0, 0)  # the same bytes on every run


def _zip(path: Path, parts: dict[str, str | bytes]) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data if isinstance(data, bytes) else data.encode())
    path.write_bytes(buffer.getvalue())


# ---- Word: headings, tracked changes, a table inside a table -------------------------------


def _p(text: str, style: str | None = None) -> str:
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f'<w:p>{props}<w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def _cell(content: str) -> str:
    return f'<w:tc><w:tcPr><w:tcW w:w="2400" w:type="dxa"/></w:tcPr>{content}</w:tc>'


def _row(*cells: str) -> str:
    return "<w:tr>" + "".join(cells) + "</w:tr>"


def _table(*rows: str) -> str:
    grid = '<w:tblGrid><w:gridCol w:w="2400"/><w:gridCol w:w="2400"/></w:tblGrid>'
    props = '<w:tblPr><w:tblW w:w="0" w:type="auto"/></w:tblPr>'
    return f"<w:tbl>{props}{grid}{''.join(rows)}</w:tbl>"


INS = 'w:id="{id}" w:author="Reviewer" w:date="2026-12-01T10:00:00Z"'


def make_docx() -> None:
    # A table two levels deep: Docling drops these, so they are read from the XML.
    deep = _table(
        _row(_cell(_p("Online")), _cell(_p("Never"))),
        _row(_cell(_p("In store")), _cell(_p("Store credit"))),
    )
    nested = _table(
        _row(_cell(_p("Card")), _cell(_p("Refund in 5 days"))),
        _row(_cell(_p("Voucher")), _cell(_p("Refund in 1 day"))),
        _row(_cell(_p("Gift card")), _cell(_p("Rules:") + deep + _p(""))),
    )
    body = "".join(
        [
            _p("1 Introduction", "Heading1"),
            _p("The shop sells shoes online."),
            _p("1.1 Refunds", "Heading2"),
            # An inserted run: kept when changes are accepted.
            '<w:p><w:r><w:t xml:space="preserve">Refunds are paid within 30 days</w:t></w:r>'
            f'<w:ins {INS.format(id=1)}><w:r><w:t xml:space="preserve"> to the original card'
            "</w:t></w:r></w:ins><w:r><w:t>.</w:t></w:r></w:p>",
            # A deleted run: removed when changes are accepted.
            '<w:p><w:r><w:t xml:space="preserve">Shipping is </w:t></w:r>'
            f'<w:del {INS.format(id=2)}><w:r><w:delText xml:space="preserve">not </w:delText>'
            "</w:r></w:del><w:r><w:t>free.</w:t></w:r></w:p>",
            # A deleted paragraph mark: the two paragraphs become one when accepted.
            "<w:p><w:pPr><w:rPr>"
            f"<w:del {INS.format(id=3)}/>"
            '</w:rPr></w:pPr><w:r><w:t xml:space="preserve">Returns need a receipt</w:t></w:r>'
            '</w:p><w:p><w:r><w:t xml:space="preserve"> and the original box.</w:t></w:r></w:p>',
            # A whole paragraph inserted.
            f"<w:p><w:pPr><w:rPr><w:ins {INS.format(id=4)}/></w:rPr></w:pPr>"
            f"<w:ins {INS.format(id=5)}><w:r><w:t>Gift cards are never refunded.</w:t></w:r>"
            "</w:ins></w:p>",
            _p("2 Payment rules", "Heading1"),
            _table(
                _row(_cell(_p("Method")), _cell(_p("Rule"))),
                _row(_cell(_p("Card")), _cell(_p("Paid at checkout."))),
                _row(_cell(_p("Refund times")), _cell(_p("See below:") + nested + _p(""))),
            ),
            _p("The end of the rules."),
            '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>',
        ]
    )
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'
    styles = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="{W}">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        '<w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/>'
        '<w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style>'
        "</w:styles>"
    )
    rels_root = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    rels_doc = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )
    types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        "</Types>"
    )
    _zip(
        HERE / "refunds.docx",
        {
            "[Content_Types].xml": types,
            "_rels/.rels": rels_root,
            "word/_rels/document.xml.rels": rels_doc,
            "word/document.xml": document,
            "word/styles.xml": styles,
        },
    )


# ---- PDF: page 1 has a text layer, page 2 is a scan (an image only) ------------------------


def _scan(lines: list[str]) -> tuple[int, int, bytes]:
    from PIL import Image, ImageDraw, ImageFont

    width, height = 1240, 1754  # A4 at 150 dpi
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=40)
    for index, line in enumerate(lines):
        draw.text((120, 160 + index * 80), line, fill=0, font=font)
    return width, height, image.tobytes()


def make_pdf() -> None:
    text_page = (
        "BT /F1 20 Tf 72 760 Td (Checkout rules) Tj ET\n"
        "BT /F1 12 Tf 72 720 Td (Users pay by card or voucher.) Tj ET\n"
        "BT /F1 12 Tf 72 700 Td (A receipt is sent by email.) Tj ET\n"
    ).encode("latin-1")
    width, height, pixels = _scan(
        ["Scanned page", "Refunds go back to the card.", "Vouchers never expire."]
    )
    image = zlib.compress(pixels)
    scan_page = b"q 595 0 0 842 0 0 cm /Im1 Do Q\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(text_page) + text_page + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 7 0 R"
        b" /Resources << /XObject << /Im1 8 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(scan_page) + scan_page + b"endstream",
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray"
        b" /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n"
        % (width, height, len(image))
        + image
        + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    (HERE / "checkout.pdf").write_bytes(bytes(out))


# ---- Excel, Markdown, text, CSV ------------------------------------------------------------


def make_xlsx() -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Rules"
    for row in (
        ("ID", "Rule"),
        ("BR-1", "Refund within 30 days"),
        ("BR-2", "Free shipping over 50"),
    ):
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    # openpyxl writes the time of the run: rewrite the parts with a fixed time.
    with zipfile.ZipFile(buffer) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    _zip(HERE / "rules.xlsx", parts)


MARKDOWN = """# Checkout

The shop takes payments online. See [the policy](https://example.com/policy).

## Cards

- Visa and Mastercard
- Cards are checked with the bank

| Method | Limit |
| --- | --- |
| Card | 5000 |
| Voucher | 200 |
"""

TEXT = """Checkout
========

Users pay by card.

Refunds
-------
1. A refund goes back to the card.
2. A refund takes 5 days.
"""

CSV = 'id,rule\nBR-1,"Refund within 30 days, to the card"\nBR-2,Free shipping\n'


def main() -> None:
    make_docx()
    make_pdf()
    make_xlsx()
    (HERE / "checkout.md").write_text(MARKDOWN, encoding="utf-8", newline="\n")
    (HERE / "refunds.txt").write_text(TEXT, encoding="utf-8", newline="\n")
    (HERE / "rules.csv").write_text(CSV, encoding="utf-8", newline="\n")
    print("fixtures written to", HERE)


if __name__ == "__main__":
    main()
