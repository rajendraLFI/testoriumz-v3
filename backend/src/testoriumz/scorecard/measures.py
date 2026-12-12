"""One pure function per measure family (decision 0002, S4)."""

import difflib
from collections.abc import Mapping, Set


def precision_recall(expected: Set[object], got: Set[object]) -> tuple[float, float]:
    """(precision, recall). An empty side counts as fully right."""
    hit = len(expected & got)
    precision = hit / len(got) if got else 1.0
    recall = hit / len(expected) if expected else 1.0
    return precision, recall


def accuracy(expected: Mapping[str, object], got: Mapping[str, object]) -> float:
    """Share of expected keys whose value is right; a missing key is wrong."""
    if not expected:
        return 1.0
    return sum(1 for key, value in expected.items() if got.get(key) == value) / len(expected)


def edit_ratio(generated: str, approved: str) -> float:
    """0.0 = approved as generated; 1.0 = fully rewritten."""
    return 1.0 - difflib.SequenceMatcher(None, generated, approved).ratio()
