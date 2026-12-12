"""Our own readers for plain text and CSV (decision 0016, P2).

Docling does not read plain text, and reading it as Markdown would misread `#` and `*`.
The rules here are format rules only: underlines, section numbers and list markers.
"""

import csv
import io
import re

from testoriumz.modules.document_understanding.stages.s02_parse.blocks import RawItem

_UNDERLINE = re.compile(r"^(=+|-+)$")
_UNDERLINE_MIN = 3
# "1 Introduction", "1.2.3 Card payments": a number without a trailing full stop.
_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+)*)\s+\S")
# Full stops, exclamation and question marks of Latin and CJK scripts.
_SENTENCE_END = (".", "!", "?", ";", ":", "\u3002", "\uff01", "\uff1f")
# "1. ", "2) ", "a) ", "- ", "* ", "• ".
_LIST_MARKER = re.compile(r"^(?:\d+[.)]|[a-z][.)]|[-*•‣◦▪])\s+", re.IGNORECASE)
_CSV_DELIMITERS = (",", ";", "\t", "|")
CELL_JOIN = " | "


def _underline_level(line: str) -> int:
    stripped = line.strip()
    if len(stripped) < _UNDERLINE_MIN or not _UNDERLINE.match(stripped):
        return 0
    return 1 if stripped[0] == "=" else 2


def _numbered_heading_level(line: str) -> int:
    match = _NUMBERED_HEADING.match(line)
    if not match or line.rstrip().endswith(_SENTENCE_END):
        return 0
    return match.group(1).count(".") + 1


def _read_block(lines: list[str]) -> list[RawItem]:
    items: list[RawItem] = []
    paragraph: list[str] = []
    in_list = False

    def flush() -> None:
        nonlocal in_list
        if paragraph:
            items.append(RawItem("paragraph", " ".join(paragraph), None))
            paragraph.clear()
        in_list = False

    index = 0
    while index < len(lines):
        line = lines[index].strip()
        following = lines[index + 1] if index + 1 < len(lines) else ""
        underline = _underline_level(following)
        if underline and not _LIST_MARKER.match(line):
            flush()
            items.append(RawItem("heading", line, None, level=underline))
            index += 2
            continue
        level = _numbered_heading_level(line) if index == 0 else 0
        if level:
            flush()
            items.append(RawItem("heading", line, None, level=level))
        elif _LIST_MARKER.match(line):
            flush()
            items.append(RawItem("list_item", line, None))
            in_list = True
        elif in_list:
            last = items[-1]
            items[-1] = RawItem("list_item", f"{last.text} {line}", None)
        else:
            paragraph.append(line)
        index += 1
    flush()
    return items


def read_txt(text: str) -> list[RawItem]:
    """Blocks of lines split by blank lines; headings by underline or section number."""
    items: list[RawItem] = []
    block: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.strip():
            block.append(line)
        elif block:
            items.extend(_read_block(block))
            block = []
    if block:
        items.extend(_read_block(block))
    return items


def _delimiter(text: str) -> str:
    first = next((line for line in text.splitlines() if line.strip()), "")
    counts = {d: first.count(d) for d in _CSV_DELIMITERS}
    best = max(_CSV_DELIMITERS, key=lambda d: counts[d])
    return best if counts[best] else ","


def read_csv(text: str) -> list[RawItem]:
    """One table block per row, cells joined by " | "; empty rows are skipped."""
    rows = csv.reader(io.StringIO(text), delimiter=_delimiter(text))
    return [
        RawItem("table", CELL_JOIN.join(cell.strip() for cell in row), None)
        for row in rows
        if any(cell.strip() for cell in row)
    ]
