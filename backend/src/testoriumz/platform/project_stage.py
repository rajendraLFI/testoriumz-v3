"""Which module of a project needs attention next, and the one status line that says why
(the Projects board, plan section 7.1).

Until V9 the counts that do not exist yet are passed as zero, so every project shows
Requirements as its next module.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Module = Literal["requirements", "test_plan", "test_lab", "analyse"]


@dataclass(frozen=True)
class ProjectProgress:
    has_document: bool
    criteria_total: int
    criteria_settled: int
    cases_total: int
    cases_approved: int
    data_sets_total: int
    data_sets_approved: int
    run_active: bool
    has_run: bool
    last_run_blocked: int


def next_module(p: ProjectProgress) -> Module:
    # A live run or a blocked last run needs attention first, whatever else is open.
    if p.run_active or p.last_run_blocked:
        return "test_lab"
    if not p.has_document or p.criteria_total == 0 or p.criteria_settled < p.criteria_total:
        return "requirements"
    if (
        p.cases_total == 0
        or p.cases_approved < p.cases_total
        or p.data_sets_approved < p.data_sets_total
    ):
        return "test_plan"
    if not p.has_run:
        return "test_lab"
    return "analyse"


def _count(n: int, total: int, one: str, many: str) -> str:
    return f"{n} of {total} {one if total == 1 else many}"


def status_line(p: ProjectProgress) -> str:
    """The line on the project card. Checks run in the same order as `next_module`, so the
    line always explains the column the card is in. Display text, in simple English."""
    if p.run_active:
        return "A run is in progress"
    if p.last_run_blocked:
        cases = "case" if p.last_run_blocked == 1 else "cases"
        return f"{p.last_run_blocked} {cases} could not run in the last run"
    if not p.has_document:
        return "No document yet"
    if p.criteria_total == 0:
        return "No criteria yet"
    if p.criteria_settled < p.criteria_total:
        count = _count(p.criteria_settled, p.criteria_total, "criterion", "criteria")
        return f"{count} reviewed"
    if p.cases_total == 0:
        return "No test cases yet"
    if p.cases_approved < p.cases_total:
        return f"{_count(p.cases_approved, p.cases_total, 'case', 'cases')} approved"
    if p.data_sets_approved < p.data_sets_total:
        count = _count(p.data_sets_approved, p.data_sets_total, "data set", "data sets")
        return f"{count} approved"
    if not p.has_run:
        return "Ready to run"
    return "All cases have run"
