"""Scorecard core (decision 0002, S3 to S5). The first four tests are the plan's Task 2.0b
tests, with the import path of decision 0002 S1."""

import pytest

from testoriumz.config import Settings
from testoriumz.scorecard.core import (
    Item,
    item_counts,
    match_items,
    match_passes,
    regressions,
    score,
)

EXPECTED = [
    Item("FR-1", "A user can log in"),
    Item(None, "Orders are listed newest first"),
    Item("FR-3", "Refund within 30 days"),
]
PRODUCED = [
    Item("fr-1", "Users may sign in"),
    Item(None, "Orders are  listed newest first"),
    Item(None, "Shipping is free", proof_ok=False),
]


def test_match_by_id_then_quote() -> None:
    assert match_items(EXPECTED, PRODUCED) == [(0, 0), (1, 1)]


def test_score() -> None:
    s = score(EXPECTED, PRODUCED)
    assert s["recall"] == pytest.approx(2 / 3)
    assert s["precision"] == pytest.approx(2 / 3)
    assert s["proof_correct"] == pytest.approx(2 / 3)
    assert s["invented_as_stated"] == 1.0


def test_empty_sides() -> None:
    assert score([], [])["recall"] == 1.0


def test_regressions() -> None:
    base = {"recall": 0.90, "invented_as_stated": 0.0}
    assert regressions(base, {"recall": 0.89, "invented_as_stated": 1.0}, 0.02) == [
        "invented_as_stated:0.000->1.000"
    ]
    assert regressions(base, {"recall": 0.85, "invented_as_stated": 0.0}, 0.02) == [
        "recall:0.900->0.850"
    ]
    assert regressions(base, {"recall": 0.95}, 0.02) == ["invented_as_stated:missing"]


# ---- pass 3: the same actor and overlapping wording (S3) ---------------------------------


def test_a_longer_quote_by_the_same_actor_matches_in_pass_3() -> None:
    expected = [Item(None, "send a receipt by email", actor="Customer")]
    produced = [
        Item(None, "After paying, the system will send a receipt by email.", actor="customer ")
    ]
    assert match_passes(expected, produced) == [(0, 0, 3)]
    assert match_items(expected, produced) == [(0, 0)]


def test_most_words_shared_by_the_same_actor_match() -> None:
    expected = [Item(None, "The clerk approves refunds under 500", actor="Clerk")]
    produced = [Item(None, "The clerk approves the refunds below 500", actor="clerk")]
    assert match_passes(expected, produced) == [(0, 0, 3)]


def test_a_different_actor_does_not_match_in_pass_3() -> None:
    expected = [Item(None, "send a receipt by email", actor="Customer")]
    produced = [Item(None, "The system will send a receipt by email.", actor="Admin")]
    assert match_items(expected, produced) == []


def test_pass_3_needs_an_actor_on_both_sides() -> None:
    expected = [Item(None, "send a receipt by email", actor="Customer")]
    produced = [Item(None, "The system will send a receipt by email.")]
    assert match_items(expected, produced) == []


def test_too_few_shared_words_do_not_match() -> None:
    expected = [Item(None, "The clerk approves refunds", actor="Clerk")]
    produced = [Item(None, "The clerk prints the daily sales report", actor="Clerk")]
    assert match_items(expected, produced) == []


def test_the_overlap_threshold_can_be_changed() -> None:
    expected = [Item(None, "a b c d e", actor="X")]
    produced = [Item(None, "a b c x y", actor="X")]  # 3 of 5 words: 0.6
    assert match_items(expected, produced) == [(0, 0)]
    assert match_items(expected, produced, overlap=0.7) == []


def test_pass_3_picks_the_closest_wording() -> None:
    expected = [Item(None, "the clerk approves refunds under 500", actor="Clerk")]
    produced = [
        Item(None, "the clerk approves refunds under 900 today", actor="Clerk"),
        Item(None, "the clerk approves refunds under 500 today", actor="Clerk"),
    ]
    assert match_items(expected, produced) == [(0, 1)]


def test_an_item_is_matched_once_and_earlier_passes_win() -> None:
    expected = [
        Item("FR-1", "Customer gets a receipt", actor="Customer"),
        Item(None, "Customer gets a receipt by email", actor="Customer"),
    ]
    produced = [Item("FR-1", "Customer gets a receipt by email", actor="Customer")]
    assert match_passes(expected, produced) == [(0, 0, 1)]


def test_score_counts_pass_3_pairs_and_actor_correct() -> None:
    expected = [
        Item("FR-1", "Customer pays by card", actor="Customer"),
        Item("FR-2", "Clerk issues the refund", actor="Clerk"),
        Item(None, "send a receipt by email", actor="Customer"),
        Item("FR-4", "Reports are kept a year"),
    ]
    produced = [
        Item("FR-1", "Customer pays by card", actor="Customer"),
        Item("FR-2", "Clerk issues the refund", actor="Manager"),
        Item(None, "The system will send a receipt by email", actor="customer"),
        Item("FR-4", "Reports are kept a year", actor="System"),
    ]
    s = score(expected, produced)
    assert s["recall"] == 1.0
    assert s["matched_by_actor"] == 1.0
    # FR-1 and the receipt agree, FR-2 does not; FR-4 has no expected actor.
    assert s["actor_correct"] == pytest.approx(2 / 3)


def test_actor_correct_is_shown_only_when_it_has_data() -> None:
    assert "actor_correct" not in score(EXPECTED, PRODUCED)
    assert score(EXPECTED, PRODUCED)["matched_by_actor"] == 0.0


# ---- the regression gate (S5) ------------------------------------------------------------


def test_one_lost_item_is_not_a_regression() -> None:
    base = {"recall": 1.0}
    # 10 items: losing one is 0.1, more than the tolerance, but only one item.
    assert regressions(base, {"recall": 0.9}, 0.02, sizes={"recall": 10}) == []
    assert regressions(base, {"recall": 0.8}, 0.02, sizes={"recall": 10}) == ["recall:1.000->0.800"]


def test_many_items_within_the_tolerance_are_not_a_regression() -> None:
    base = {"recall": 0.95}
    # 200 items: 0.94 is two lost items, but only 0.01 worse.
    assert regressions(base, {"recall": 0.94}, 0.02, sizes={"recall": 200}) == []
    assert regressions(base, {"recall": 0.92}, 0.02, sizes={"recall": 200}) == [
        "recall:0.950->0.920"
    ]


def test_any_rise_in_invented_items_is_a_regression() -> None:
    sizes = {"invented_as_stated": 100}
    assert regressions({"invented_as_stated": 2.0}, {"invented_as_stated": 3.0}, 0.02, sizes) == [
        "invented_as_stated:2.000->3.000"
    ]
    assert regressions({"invented_as_stated": 2.0}, {"invented_as_stated": 1.0}, 0.02) == []


def test_better_numbers_and_information_lines_are_never_regressions() -> None:
    base = {"recall": 0.8, "matched_by_actor": 5.0}
    assert regressions(base, {"recall": 0.9, "matched_by_actor": 0.0}, 0.02) == []


def test_item_counts_give_each_measure_its_size() -> None:
    counts = item_counts(EXPECTED, PRODUCED)
    assert counts["recall"] == 3 and counts["precision"] == 3 and counts["proof_correct"] == 3


def test_the_thresholds_live_in_settings() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.scorecard_tolerance == 0.02
    assert settings.scorecard_word_overlap == 0.6
