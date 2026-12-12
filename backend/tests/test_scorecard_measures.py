"""Scorecard measures (decision 0002, S4). The plan's Task 2.1 tests, with the import path
of decision 0002 S1."""

import pytest

from testoriumz.scorecard.measures import accuracy, edit_ratio, precision_recall


def test_precision_recall() -> None:
    assert precision_recall({"a", "b", "c", "d"}, {"a", "b", "x"}) == pytest.approx((2 / 3, 0.5))


def test_precision_recall_empty_sides() -> None:
    assert precision_recall(set(), set()) == (1.0, 1.0)
    assert precision_recall({"a"}, set()) == (1.0, 0.0)


def test_accuracy_counts_missing_as_wrong() -> None:
    assert accuracy({"f1": "brd", "f2": "annex"}, {"f1": "brd"}) == 0.5


def test_edit_ratio() -> None:
    assert edit_ratio("same text", "same text") == 0.0
    assert edit_ratio("abc", "xyz") == 1.0
