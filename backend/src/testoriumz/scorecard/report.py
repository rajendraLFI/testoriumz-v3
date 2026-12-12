"""The report table and the baseline (decision 0002, S4 and S5)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from testoriumz.scorecard.core import (
    INFORMATION,
    LOWER_IS_BETTER,
    Item,
    item_counts,
    regressions,
    score,
)
from testoriumz.scorecard.measures import accuracy, precision_recall
from testoriumz.text.normalize import normalise

# Column order. A measure gets a column only when some row has it (S4).
MEASURES: tuple[str, ...] = (
    "recall",
    "precision",
    "proof_correct",
    "invented_as_stated",
    "actor_correct",
    "matched_by_actor",
    "contradiction_recall",
    "criteria_coverage",
    "document_role_accuracy",
    "relation_precision",
)
COUNTS = LOWER_IS_BETTER | INFORMATION  # added up in the total, not averaged


@dataclass
class Row:
    name: str
    values: dict[str, float] = field(default_factory=dict)
    sizes: dict[str, int] = field(default_factory=dict)
    note: str = ""  # shown instead of numbers, e.g. "no produced.json yet"


def _k(text: object) -> str:
    return normalise(str(text or "")).casefold()


def _items(answer: Mapping[str, Any]) -> list[Item]:
    return [
        Item(
            doc_id=r.get("id"),
            quote=r["quote"],
            stated=r.get("stated", True),
            proof_ok=r.get("proof_ok", True),
            actor=r.get("actor"),
        )
        for r in answer.get("requirements", [])
    ]


def measure_set(
    name: str, expected: Mapping[str, Any], produced: Mapping[str, Any], *, overlap: float
) -> Row:
    """Every measure whose key is in both files (S4)."""
    row = Row(name)

    def both(key: str) -> bool:
        return key in expected and key in produced

    if both("requirements"):
        e, p = _items(expected), _items(produced)
        row.values.update(score(e, p, overlap=overlap))
        sizes = item_counts(e, p, overlap=overlap)
        row.sizes.update({k: v for k, v in sizes.items() if k in row.values})
    if both("contradictions"):
        e_set = {frozenset(_k(q) for q in c["quotes"]) for c in expected["contradictions"]}
        p_set = {frozenset(_k(q) for q in c["quotes"]) for c in produced["contradictions"]}
        row.values["contradiction_recall"] = precision_recall(e_set, p_set)[1]
        row.sizes["contradiction_recall"] = len(e_set)
    if both("criteria"):
        e_pairs = {(_k(c["requirement"]), _k(c["dimension"])) for c in expected["criteria"]}
        p_pairs = {(_k(c["requirement"]), _k(c["dimension"])) for c in produced["criteria"]}
        row.values["criteria_coverage"] = precision_recall(e_pairs, p_pairs)[1]
        row.sizes["criteria_coverage"] = len(e_pairs)
    if both("documents"):
        e_roles = {d["file"]: _k(d["role"]) for d in expected["documents"]}
        p_roles = {d["file"]: _k(d["role"]) for d in produced["documents"]}
        row.values["document_role_accuracy"] = accuracy(e_roles, p_roles)
        row.sizes["document_role_accuracy"] = len(e_roles)
    if both("relations"):
        e_links = {(_k(r["from"]), _k(r["to"]), _k(r["type"])) for r in expected["relations"]}
        p_links = {(_k(r["from"]), _k(r["to"]), _k(r["type"])) for r in produced["relations"]}
        row.values["relation_precision"] = precision_recall(e_links, p_links)[0]
        row.sizes["relation_precision"] = len(p_links)
    return row


def total_row(rows: list[Row]) -> Row:
    """Items added up over all sets, not an average of averages (S5)."""
    total = Row("total")
    for name in MEASURES:
        having = [r for r in rows if name in r.values]
        if not having:
            continue
        if name in COUNTS:
            total.values[name] = sum(r.values[name] for r in having)
            continue
        size = sum(r.sizes.get(name, 0) for r in having)
        hits = sum(round(r.values[name] * r.sizes.get(name, 0)) for r in having)
        total.values[name] = hits / size if size else 1.0
        total.sizes[name] = size
    return total


def _target(name: str, targets: Mapping[str, float]) -> str:
    if name not in targets:
        return "-"
    value = targets[name]
    if name in LOWER_IS_BETTER:
        return f"= {value:g}" if value == 0 else f"≤ {value:g}"
    return f"≥ {value:.2f}"


def _cell(name: str, row: Row) -> str:
    if name not in row.values:
        return "-"
    value = row.values[name]
    return f"{value:g}" if name in COUNTS else f"{value:.3f}"


def render(rows: list[Row], total: Row | None, targets: Mapping[str, float]) -> str:
    """The table. `total` is None when no set has been scored yet."""
    every = [*rows, *([total] if total is not None else [])]
    columns = [m for m in MEASURES if any(m in r.values for r in every)]
    table = [["set", *columns], ["target", *(_target(c, targets) for c in columns)]]
    if not columns:  # nothing scored yet: only the notes
        table = []
    for row in every:
        table.append(
            [row.name, row.note] if row.note else [row.name, *(_cell(c, row) for c in columns)]
        )
    widths = [
        max(len(line[i]) for line in table if i < len(line))
        for i in range(max(len(line) for line in table))
    ]
    return "\n".join(
        " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(line)).rstrip() for line in table
    )


def baseline_of(rows: list[Row], total: Row) -> dict[str, Any]:
    return {
        "sets": {r.name: {"values": r.values, "sizes": r.sizes} for r in rows if not r.note},
        "total": {"values": total.values, "sizes": total.sizes},
    }


def compare(
    baseline: Mapping[str, Any], rows: list[Row], total: Row | None, tolerance: float
) -> list[str]:
    """`<set>: <problem>` for every regression; `total` too when it is given."""
    problems: list[str] = []
    current = {r.name: r for r in rows}
    for name, saved in baseline.get("sets", {}).items():
        if name not in current:
            if total is not None:  # a whole-corpus run: a set disappeared
                problems.append(f"{name}: set missing")
            continue
        row = current[name]
        problems += [
            f"{name}: {p}" for p in regressions(saved["values"], row.values, tolerance, row.sizes)
        ]
    if total is not None and "total" in baseline:
        saved_total = baseline["total"]["values"]
        problems += [
            f"total: {p}" for p in regressions(saved_total, total.values, tolerance, total.sizes)
        ]
    return problems
