"""Mask personal data and secrets before text leaves for the AI provider (decision 0003).

Format rules only: the *shape* of an email, a phone or card number, an IBAN, or a value
written after a secret's label. Never content rules, so it works for any document, in any
industry or language. Business values (amounts, dates, percentages, requirement IDs) do
not have these shapes and pass unchanged.

A value becomes `«KIND_xxxxxx»`, from a salted SHA-256 of the value, so the same value
always gets the same placeholder for the same salt (the answer cache keeps working) and
the placeholder holds no part of the value.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

PLACEHOLDER = re.compile(r"«[A-Z]+_[0-9a-f]+»")
_SHORTEST_HASH = 6


def _luhn_valid(raw: str) -> bool:
    digits = [int(c) for c in raw if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for position, digit in enumerate(reversed(digits)):
        if position % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _phone_length(raw: str) -> bool:
    return 10 <= sum(c.isdigit() for c in raw) <= 15


# A number stands alone: not joined to a word or ID (`REF-123`, `v2`) and not part of a
# decimal (`12.34`). A full stop or comma after it (the end of a sentence) is fine.
_START = r"(?<![\w/-])(?<!\d[.,])"
_END = r"(?!\w|[.,]\d)"


@dataclass(frozen=True)
class _Rule:
    kind: str
    pattern: re.Pattern[str]
    # The group that holds the value; 0 = the whole match. For SECRET the label stays.
    group: int = 0
    check: Callable[[str], bool] | None = None


# Order matters: a secret's value is taken first, so an email used as a password is one
# SECRET; IBAN and card come before phone, whose shape is looser.
_RULES: tuple[_Rule, ...] = (
    _Rule(
        "SECRET",
        re.compile(
            r"(?i)\b(?:password|passwd|pwd|secret|api[_ -]?key|access[_ -]?key|token)"
            r"\s*[:=]\s*([^\s«»]{6,})"
        ),
        group=1,
    ),
    _Rule("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    _Rule("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
    _Rule("CARD", re.compile(rf"{_START}(?:\d[ -]?){{12,18}}\d{_END}"), check=_luhn_valid),
    _Rule("PHONE", re.compile(rf"{_START}\+?\d[\d ()-]{{8,}}\d{_END}"), check=_phone_length),
)


class Masker:
    """Masks text and puts the values back. One masker per AI call: it only unmasks the
    placeholders it made itself."""

    def __init__(self, salt: str) -> None:
        self._salt = salt
        self._values: dict[str, str] = {}
        self._counts: Counter[str] = Counter()

    def _placeholder(self, kind: str, value: str) -> str:
        digest = hashlib.sha256(f"{self._salt}\x00{kind}\x00{value}".encode()).hexdigest()
        size = _SHORTEST_HASH
        while True:
            placeholder = f"«{kind}_{digest[:size]}»"
            if self._values.setdefault(placeholder, value) == value:
                return placeholder
            size += 2  # two values share the short form: use a longer one

    def mask(self, text: str) -> str:
        for rule in _RULES:
            text = rule.pattern.sub(partial(self._replace, rule), text)
        return text

    def _replace(self, rule: _Rule, match: re.Match[str]) -> str:
        value = match.group(rule.group)
        if rule.check is not None and not rule.check(value):
            return match.group(0)
        self._counts[rule.kind] += 1
        placeholder = self._placeholder(rule.kind, value)
        if rule.group == 0:
            return placeholder
        start, end = match.span(rule.group)
        whole, offset = match.group(0), match.start(0)
        return whole[: start - offset] + placeholder + whole[end - offset :]

    def unmask(self, text: str) -> str:
        """Puts back the values of this masker's placeholders; any other text is kept."""
        return PLACEHOLDER.sub(lambda m: self._values.get(m.group(0), m.group(0)), text)

    def counts(self) -> dict[str, int]:
        """How many values were masked, by kind. Never the values."""
        return dict(self._counts)
