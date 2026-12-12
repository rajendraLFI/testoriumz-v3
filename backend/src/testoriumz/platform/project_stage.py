"""Which module of a project needs attention next (the Projects board, plan section 7.1).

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
