"""Reader output → blocks with heading path and offsets in the version text (0016, P3)."""

from dataclasses import dataclass
from typing import Literal

BlockKind = Literal["heading", "paragraph", "list_item", "table", "cell", "image"]
SEPARATOR = "\n\n"


@dataclass(frozen=True)
class RawItem:
    kind: BlockKind
    text: str
    page: int | None
    level: int = 0  # headings only: 1 = top level
    flags: tuple[str, ...] = ()  # for example "ocr", "from_figure", "tracked_change"


@dataclass(frozen=True)
class Block:
    position: int
    kind: BlockKind
    text: str
    page: int | None
    path: tuple[str, ...]  # heading chain, the block's own heading included
    start: int
    end: int
    level: int = 0
    flags: tuple[str, ...] = ()


def build_blocks(items: list[RawItem]) -> tuple[list[Block], str]:
    """Drop empty items, track the heading path, and join the texts with a blank line."""
    blocks: list[Block] = []
    parts: list[str] = []
    stack: list[tuple[int, str]] = []
    offset = 0
    for item in items:
        if not item.text.strip():
            continue
        if item.kind == "heading":
            while stack and stack[-1][0] >= item.level:
                stack.pop()
            stack.append((item.level, item.text.strip()))
        if parts:
            offset += len(SEPARATOR)
        start, end = offset, offset + len(item.text)
        blocks.append(
            Block(
                position=len(blocks),
                kind=item.kind,
                text=item.text,
                page=item.page,
                path=tuple(title for _, title in stack),
                start=start,
                end=end,
                level=item.level if item.kind == "heading" else 0,
                flags=item.flags,
            )
        )
        parts.append(item.text)
        offset = end
    return blocks, SEPARATOR.join(parts)


def parse_status(
    *, ocr_pages_needed: int, ocr_page_limit: int
) -> Literal["parsed", "requires_review"]:
    return "requires_review" if ocr_pages_needed > ocr_page_limit else "parsed"
