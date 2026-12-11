"""One quote check for every proof span (from-scratch blueprint 1.5)."""

import unicodedata

_TRANSLATE = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',  # curly quotes
        "\u2013": "-",
        "\u2014": "-",
        "\u00a0": " ",  # dashes, no-break space
    }
)


def _normalise_with_map(text: str) -> tuple[str, list[int]]:
    """Normalised text plus, for each of its characters, the index in the original."""
    out: list[str] = []
    index: list[int] = []
    previous_space = True  # drops leading spaces
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKC", ch).translate(_TRANSLATE):
            if c.isspace():
                if previous_space:
                    continue
                out.append(" ")
                previous_space = True
            else:
                out.append(c)
                previous_space = False
            index.append(i)
    if out and out[-1] == " ":
        out.pop()
        index.pop()
    return "".join(out), index


def normalise(text: str) -> str:
    return _normalise_with_map(text)[0]


def verify_quote(quote: str, block_text: str) -> tuple[int, int] | None:
    """Offsets of the quote in the original block text, or None. Case and words must match."""
    wanted = normalise(quote)
    if not wanted:
        return None
    text, index = _normalise_with_map(block_text)
    at = text.find(wanted)
    if at < 0:
        return None
    return index[at], index[at + len(wanted) - 1] + 1
