"""Upload and block rules (decision 0016, P1 and P3). The first five tests are the plan's
Task 3a.1 tests, as written."""

from testoriumz.modules.document_understanding.stages.s02_parse.blocks import (
    RawItem,
    build_blocks,
    parse_status,
)
from testoriumz.modules.documents.versions import (
    KnownVersion,
    can_delete_version,
    decide_upload,
    title_stem,
)

KNOWN = [KnownVersion("d1", "Checkout_BRD_v4.1.pdf", 2, "aaa")]


def test_title_stem() -> None:
    assert title_stem("Checkout_BRD_v4.2.pdf") == "checkout brd"
    assert title_stem("checkout-brd Version 3.docx") == "checkout brd"
    assert title_stem("Payments (2).pdf") == "payments"


def test_upload_decisions() -> None:
    assert decide_upload(KNOWN, "anything.pdf", "aaa") == ("duplicate", "d1")
    assert decide_upload(KNOWN, "Checkout_BRD_v4.2.pdf", "bbb") == ("new_version", "d1")
    assert decide_upload(KNOWN, "Refunds.pdf", "ccc") == ("new_document", None)


def test_only_newest_version_can_be_deleted() -> None:
    assert can_delete_version(3, latest=3)
    assert not can_delete_version(2, latest=3)


def test_blocks_have_paths_and_offsets() -> None:
    items = [
        RawItem("heading", "1 Introduction", 1, level=1),
        RawItem("paragraph", "Purpose of the system.", 1),
        RawItem("paragraph", "   ", 1),
        RawItem("heading", "1.1 Scope", 1, level=2),
        RawItem("paragraph", "Web shop only.", 2),
        RawItem("heading", "2 Login", 2, level=1),
        RawItem("list_item", "Users sign in with email.", 2),
    ]
    blocks, text = build_blocks(items)
    assert [b.position for b in blocks] == [0, 1, 2, 3, 4, 5]
    assert blocks[3].path == ("1 Introduction", "1.1 Scope")
    assert blocks[5].path == ("2 Login",)
    assert all(text[b.start : b.end] == b.text for b in blocks)


def test_parse_status() -> None:
    assert parse_status(ocr_pages_needed=3, ocr_page_limit=50) == "parsed"
    assert parse_status(ocr_pages_needed=51, ocr_page_limit=50) == "requires_review"


# ---- added for V3 ------------------------------------------------------------------------


def test_title_stem_keeps_words_that_only_look_like_versions() -> None:
    assert title_stem("Vendor onboarding.docx") == "vendor onboarding"
    assert title_stem("FNB_eSIM_wearables_BRS_V02.5.docx") == "fnb esim wearables brs"
    assert title_stem("Release v2 notes.pdf") == "release v2 notes"  # marker not at the end


def test_a_duplicate_wins_over_a_matching_stem() -> None:
    known = [KnownVersion("d1", "Shop.pdf", 1, "aaa"), KnownVersion("d2", "Other.pdf", 1, "bbb")]
    assert decide_upload(known, "Shop v2.pdf", "bbb") == ("duplicate", "d2")


def test_a_new_version_goes_to_the_document_with_the_newest_matching_version() -> None:
    known = [KnownVersion("d1", "Shop v1.pdf", 1, "a"), KnownVersion("d2", "shop (2).pdf", 4, "b")]
    assert decide_upload(known, "SHOP_v5.pdf", "c") == ("new_version", "d2")


def test_blocks_keep_level_flags_and_trim_nothing_inside() -> None:
    items = [
        RawItem("heading", "Login", 1, level=2),
        RawItem("image", "Start → Pay", 1, flags=("from_figure",)),
        RawItem("paragraph", "  Indented text  ", None),
    ]
    blocks, text = build_blocks(items)
    assert (blocks[0].level, blocks[1].flags, blocks[2].page) == (2, ("from_figure",), None)
    assert blocks[2].text == "  Indented text  "
    assert all(text[b.start : b.end] == b.text for b in blocks)
    assert text.count("\n\n") == 2


def test_a_deeper_heading_after_a_shallower_one_resets_the_path() -> None:
    items = [
        RawItem("heading", "A", 1, level=1),
        RawItem("heading", "A.1", 1, level=2),
        RawItem("heading", "A.1.1", 1, level=3),
        RawItem("heading", "B", 1, level=1),
        RawItem("paragraph", "text", 1),
    ]
    blocks, _ = build_blocks(items)
    assert blocks[2].path == ("A", "A.1", "A.1.1")
    assert blocks[4].path == ("B",)


def test_no_items_give_no_text() -> None:
    assert build_blocks([]) == ([], "")
