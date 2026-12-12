"""Our own readers for TXT and CSV (decision 0016, P2). Docling does not read plain text,
and treating it as Markdown would misread `#` and `*`."""

from testoriumz.modules.document_understanding.stages.s02_parse.blocks import RawItem
from testoriumz.modules.document_understanding.stages.s02_parse.text import read_csv, read_txt


def _shape(items: list[RawItem]) -> list[tuple[str, str, int]]:
    return [(i.kind, i.text, i.level) for i in items]


def test_underlined_headings() -> None:
    text = "Checkout\n========\n\nThe shop.\n\nLogin\n-----\nUsers sign in.\n"
    assert _shape(read_txt(text)) == [
        ("heading", "Checkout", 1),
        ("paragraph", "The shop.", 0),
        ("heading", "Login", 2),
        ("paragraph", "Users sign in.", 0),
    ]


def test_numbered_headings_get_their_depth_and_numbered_sentences_are_list_items() -> None:
    text = (
        "1 Introduction\nWhy we build it.\n\n1.2.3 Card payments\n\n"
        "1. Users pay by card.\n2. Users get a receipt.\n"
    )
    assert _shape(read_txt(text)) == [
        ("heading", "1 Introduction", 1),
        ("paragraph", "Why we build it.", 0),
        ("heading", "1.2.3 Card payments", 3),
        ("list_item", "1. Users pay by card.", 0),
        ("list_item", "2. Users get a receipt.", 0),
    ]


def test_bullets_and_joined_paragraph_lines() -> None:
    text = "The system shall\nsend a receipt.\n\n- by email\n* by SMS\n• in the app\n"
    assert _shape(read_txt(text)) == [
        ("paragraph", "The system shall send a receipt.", 0),
        ("list_item", "- by email", 0),
        ("list_item", "* by SMS", 0),
        ("list_item", "• in the app", 0),
    ]


def test_markdown_signs_in_plain_text_stay_text() -> None:
    assert _shape(read_txt("# not a heading here\n")) == [("paragraph", "# not a heading here", 0)]


def test_txt_has_no_pages_and_windows_line_ends_work() -> None:
    items = read_txt("Title\r\n=====\r\n\r\nBody\r\n")
    assert _shape(items) == [("heading", "Title", 1), ("paragraph", "Body", 0)]
    assert all(i.page is None for i in items)


def test_csv_gives_one_table_block_per_row() -> None:
    items = read_csv('id,rule\nBR-1,"Refund within 30 days, by card"\n\nBR-2,Free shipping\n')
    assert _shape(items) == [
        ("table", "id | rule", 0),
        ("table", "BR-1 | Refund within 30 days, by card", 0),
        ("table", "BR-2 | Free shipping", 0),
    ]


def test_csv_with_semicolons() -> None:
    assert [i.text for i in read_csv("id;rule\nBR-1;Pay\n")] == ["id | rule", "BR-1 | Pay"]
