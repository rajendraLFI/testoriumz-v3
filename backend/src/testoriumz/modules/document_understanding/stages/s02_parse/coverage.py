"""The text-kept check (decision 0016, P4): which words of the file are not in the blocks.

Words are compared in order, folded, ignoring spacing and punctuation, so it works for any
language. The ratio counts the file's words found in the blocks; words the reader added
(page numbers, table separators) do not raise it.
"""

import difflib
import re
from dataclasses import dataclass, field

_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class TextKept:
    ratio: float
    missing: list[str] = field(default_factory=list)  # missing passages, in file order


def _words(text: str) -> list[str]:
    return _WORD.findall(text)


def text_kept(source_text: str, blocks_text: str) -> TextKept:
    source = _words(source_text)
    if not source:
        return TextKept(1.0)
    folded = [w.casefold() for w in source]
    matcher = difflib.SequenceMatcher(
        None, folded, [w.casefold() for w in _words(blocks_text)], autojunk=False
    )
    kept = 0
    missing: list[str] = []
    cursor = 0
    for match in matcher.get_matching_blocks():
        if match.a > cursor:
            missing.append(" ".join(source[cursor : match.a]))
        kept += match.size
        cursor = match.a + match.size
    return TextKept(kept / len(source), missing)
