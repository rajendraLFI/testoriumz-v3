"""Matching, scores and the regression gate (decision 0002, S3 to S5).

Plain code, never an AI judge: the same files always give the same numbers.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from testoriumz.config import Settings
from testoriumz.text.normalize import normalise

# Count measures: lower is better, and any rise is a regression (S5).
LOWER_IS_BETTER = frozenset({"invented_as_stated"})
# Shown in the report, never a regression: a change here is neither better nor worse.
INFORMATION = frozenset({"matched_by_actor"})

# The thresholds live in Settings (CLAUDE.md); these are their defaults.
DEFAULT_OVERLAP: float = Settings.model_fields["scorecard_word_overlap"].default
_WORD = re.compile(r"\w+")
_EPSILON = 1e-9


@dataclass(frozen=True)
class Item:
    doc_id: str | None  # the customer's own ID, for example "FR-12"
    quote: str
    stated: bool = True
    proof_ok: bool = True  # produced items only: verify_quote passed
    actor: str | None = None  # who the requirement is for (V3d; optional in the answer)


def _key(text: str | None) -> str:
    return normalise(text or "").casefold()


def _words(item: Item) -> list[str]:
    return _WORD.findall(_key(item.quote))


def _contains(longer: list[str], shorter: list[str]) -> bool:
    size = len(shorter)
    return any(longer[i : i + size] == shorter for i in range(len(longer) - size + 1))


def _closeness(expected: Item, produced: Item, overlap: float) -> float:
    """Pass 3: 0 when the pair does not match; otherwise higher is closer."""
    if not _key(expected.actor) or _key(expected.actor) != _key(produced.actor):
        return 0.0
    a, b = _words(expected), _words(produced)
    if not a or not b:
        return 0.0
    longer, shorter = (a, b) if len(a) >= len(b) else (b, a)
    if _contains(longer, shorter):
        return 1.0 + len(shorter) / len(longer)  # containment ranks above any overlap
    shared = len(set(a) & set(b)) / max(len(set(a)), len(set(b)))
    return shared if shared + _EPSILON >= overlap else 0.0


def match_passes(
    expected: list[Item], produced: list[Item], *, overlap: float = DEFAULT_OVERLAP
) -> list[tuple[int, int, int]]:
    """(expected index, produced index, pass) for each pair; each item is used once.
    Pass 1: the customer's ID. Pass 2: the normalised quote. Pass 3: the same actor and
    overlapping wording."""
    pairs: dict[int, tuple[int, int]] = {}
    used: set[int] = set()

    def take(i: int, j: int, number: int) -> None:
        pairs[i] = (j, number)
        used.add(j)

    for i, e in enumerate(expected):
        e_id = _key(e.doc_id)
        if not e_id:
            continue
        for j, p in enumerate(produced):
            if j not in used and _key(p.doc_id) == e_id:
                take(i, j, 1)
                break
    for i, e in enumerate(expected):
        e_quote = _key(e.quote)
        if i in pairs or not e_quote:
            continue
        for j, p in enumerate(produced):
            if j not in used and _key(p.quote) == e_quote:
                take(i, j, 2)
                break
    for i, e in enumerate(expected):
        if i in pairs:
            continue
        best, best_j = 0.0, -1
        for j, p in enumerate(produced):
            if j in used:
                continue
            closeness = _closeness(e, p, overlap)
            if closeness > best:
                best, best_j = closeness, j
        if best_j >= 0:
            take(i, best_j, 3)
    return sorted((i, j, number) for i, (j, number) in pairs.items())


def match_items(
    expected: list[Item], produced: list[Item], *, overlap: float = DEFAULT_OVERLAP
) -> list[tuple[int, int]]:
    return [(i, j) for i, j, _ in match_passes(expected, produced, overlap=overlap)]


def _actor_pairs(
    expected: list[Item], produced: list[Item], pairs: list[tuple[int, int, int]]
) -> list[bool]:
    """For each matched pair with an actor on both sides: is the actor the same?"""
    return [
        _key(expected[i].actor) == _key(produced[j].actor)
        for i, j, _ in pairs
        if _key(expected[i].actor) and _key(produced[j].actor)
    ]


def score(
    expected: list[Item], produced: list[Item], *, overlap: float = DEFAULT_OVERLAP
) -> dict[str, float]:
    pairs = match_passes(expected, produced, overlap=overlap)
    matched = {j for _, j, _ in pairs}
    result = {
        "recall": len(pairs) / len(expected) if expected else 1.0,
        "precision": len(pairs) / len(produced) if produced else 1.0,
        "proof_correct": (sum(p.proof_ok for p in produced) / len(produced) if produced else 1.0),
        "invented_as_stated": float(
            sum(1 for j, p in enumerate(produced) if p.stated and j not in matched)
        ),
        "matched_by_actor": float(sum(1 for *_, number in pairs if number == 3)),
    }
    actors = _actor_pairs(expected, produced, pairs)
    if actors:  # shown only when it has data (S4)
        result["actor_correct"] = sum(actors) / len(actors)
    return result


def item_counts(
    expected: list[Item], produced: list[Item], *, overlap: float = DEFAULT_OVERLAP
) -> dict[str, int]:
    """How many items each rate is counted over: the sizes for `regressions`."""
    pairs = match_passes(expected, produced, overlap=overlap)
    return {
        "recall": len(expected),
        "precision": len(produced),
        "proof_correct": len(produced),
        "actor_correct": len(_actor_pairs(expected, produced, pairs)),
    }


def regressions(
    baseline: Mapping[str, float],
    current: Mapping[str, float],
    tolerance: float,
    sizes: Mapping[str, int] | None = None,
) -> list[str]:
    """What got worse (S5). A rate regresses when it drops by more than `tolerance` and,
    when its size is known, by more than one item. A count regresses on any rise. A
    measure in the baseline that is missing now is a regression."""
    problems: list[str] = []
    for name, before in baseline.items():
        if name in INFORMATION:
            continue
        now = current.get(name)
        if now is None:
            problems.append(f"{name}:missing")
            continue
        if name in LOWER_IS_BETTER:
            if now > before + _EPSILON:
                problems.append(f"{name}:{before:.3f}->{now:.3f}")
            continue
        worse = before - now
        size = (sizes or {}).get(name)
        lost_items = worse * size if size is not None else None
        if worse > tolerance + _EPSILON and (lost_items is None or lost_items > 1 + _EPSILON):
            problems.append(f"{name}:{before:.3f}->{now:.3f}")
    return problems
