"""The reference corpus, the report and the command (decision 0002, S2 and S5).

The document set is made up here, in code: no document file is committed (S2).
"""

import json
from pathlib import Path
from typing import Any

import pytest

from testoriumz.config import Settings
from testoriumz.scorecard.__main__ import main
from testoriumz.scorecard.corpus import check_answer, check_corpus, load_vocab_keys

EXPECTED: dict[str, Any] = {
    "about": {"industry": "retail", "language": "en"},
    "documents": [{"file": "shop-brs.docx", "role": "brd"}],
    "requirements": [
        {"id": "FR-1", "quote": "A customer can pay by card", "actor": "Customer"},
        {"id": "FR-2", "quote": "A clerk can issue a refund", "actor": "Clerk"},
        {"id": "FR-3", "quote": "Orders are listed newest first", "actor": "Customer"},
        {"id": "FR-4", "quote": "Receipts are sent by email", "actor": "Customer"},
        {"id": "FR-5", "quote": "Reports are kept for one year", "actor": "Manager"},
    ],
    "contradictions": [{"quotes": ["Refund within 30 days", "Refund within 14 days"]}],
}
PRODUCED: dict[str, Any] = {
    "documents": [{"file": "shop-brs.docx", "role": "brd"}],
    "requirements": [
        {"id": "FR-1", "quote": "A customer can pay by card", "actor": "Customer"},
        {"id": "FR-2", "quote": "A clerk can issue a refund", "actor": "Clerk"},
        {"id": "FR-3", "quote": "Orders are listed newest first", "actor": "Customer"},
        {"id": "FR-4", "quote": "Receipts are sent by email", "actor": "Customer"},
        {"id": "FR-5", "quote": "Reports are kept for one year", "actor": "Manager"},
    ],
}


class MemoryObjects:
    """The three object-store calls the scorecard makes, kept in memory."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def list_keys(self, prefix: str) -> list[str]:
        return sorted(k for k in self.objects if k.startswith(prefix))

    def get(self, key: str) -> bytes:
        return self.objects[key]

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self.objects[key] = data

    def put_json(self, key: str, value: object) -> None:
        self.put(key, json.dumps(value).encode())


def _corpus(**sets: tuple[object, object | None]) -> MemoryObjects:
    objects = MemoryObjects()
    for name, (expected, produced) in sets.items():
        objects.put(f"corpus/{name}/shop-brs.docx", b"the document")
        objects.put_json(f"corpus/{name}/expected.json", expected)
        if produced is not None:
            objects.put_json(f"corpus/{name}/produced.json", produced)
    return objects


def _run(objects: MemoryObjects, *args: str) -> int:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    return main(list(args), objects=objects, settings=settings, vocab={})


def _without(produced: dict[str, Any], *ids: str) -> dict[str, Any]:
    kept = [r for r in produced["requirements"] if r["id"] not in ids]
    return {**produced, "requirements": kept}


# ---- the answer sheet format (S2) --------------------------------------------------------


def test_a_good_answer_sheet_has_no_problems() -> None:
    assert check_answer(EXPECTED, vocab={}) == []
    assert check_answer({}, vocab={}) == []  # every key is optional


def test_a_bad_answer_sheet_lists_every_problem() -> None:
    bad = {
        "requirement": [],
        "requirements": [
            {"id": "FR-1", "quote": "  "},
            {"quote": 12},
            {"id": "FR-3"},
            {"quote": "fine", "actr": "Clerk"},
        ],
        "contradictions": [{"quotes": ["only one"]}],
        "documents": "shop.docx",
    }
    assert check_answer(bad, vocab={}) == [
        "unknown key 'requirement'",
        "requirements[0].quote is empty",
        "requirements[1].quote must be text",
        "requirements[2].quote is missing",
        "requirements[3] has unknown field 'actr'",
        "contradictions[0].quotes must be two quotes",
        "documents must be a list",
    ]


def test_an_answer_sheet_must_be_an_object() -> None:
    assert check_answer([1, 2], vocab={}) == ["the file must hold one JSON object"]


def test_vocabulary_values_are_checked_only_when_the_vocabulary_exists() -> None:
    sheet = {"documents": [{"file": "a.docx", "role": "brochure"}]}
    assert check_answer(sheet, vocab={}) == []
    vocab = {"document_roles": frozenset({"brd", "annex"})}
    assert check_answer(sheet, vocab=vocab) == [
        "documents[0].role 'brochure' is not in document_roles"
    ]


def test_vocabulary_keys_are_read_from_the_data_files(tmp_path: Path) -> None:
    (tmp_path / "document_roles.json").write_text(
        json.dumps({"kind": "document_roles", "version": 1, "items": [{"key": "brd"}]})
    )
    assert load_vocab_keys(tmp_path) == {"document_roles": frozenset({"brd"})}
    assert load_vocab_keys(tmp_path / "missing") == {}


def test_check_corpus_reports_the_bad_set_and_bad_json() -> None:
    objects = _corpus(good=(EXPECTED, PRODUCED), bad=({"requirements": [{"id": "x"}]}, None))
    objects.put("corpus/broken/expected.json", b"{not json")
    assert check_corpus(objects, "corpus/", vocab={}) == {
        "bad": ["expected.json: requirements[0].quote is missing"],
        "broken": ["expected.json: not valid JSON"],
        "good": [],
    }


# ---- the command (S1, S5) ----------------------------------------------------------------


def test_check_corpus_command_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(_corpus(good=(EXPECTED, PRODUCED)), "--check-corpus") == 0
    assert "good: OK" in capsys.readouterr().out
    bad = _corpus(good=(EXPECTED, PRODUCED), bad=({"oops": []}, None))
    assert _run(bad, "--check-corpus") == 1
    assert "bad: expected.json: unknown key 'oops'" in capsys.readouterr().out


def test_no_sets_is_reported(capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(MemoryObjects(), "--check-corpus") == 1
    assert "No document sets under corpus/" in capsys.readouterr().out


def test_the_report_has_a_row_per_set_a_total_and_the_targets(
    capsys: pytest.CaptureFixture[str],
) -> None:
    half = _without(PRODUCED, "FR-4", "FR-5")
    objects = _corpus(shop=(EXPECTED, PRODUCED), bank=(EXPECTED, half), new=(EXPECTED, None))
    assert _run(objects) == 0
    out = capsys.readouterr().out
    lines = {line.split("|")[0].strip(): line for line in out.splitlines() if "|" in line}
    assert "target" in lines and "≥ 0.90" in lines["target"]
    assert "1.000" in lines["shop"] and "0.600" in lines["bank"]
    assert "0.800" in lines["total"]  # 8 of 10 expected items, not an average of averages
    assert "no produced.json yet" in lines["new"]
    # Measures without data on both sides have no column (S4).
    assert "contradiction" not in out and "actor_correct" in out


def test_bad_files_stop_the_report(capsys: pytest.CaptureFixture[str]) -> None:
    objects = _corpus(shop=(EXPECTED, {"requirements": [{"id": "FR-1"}]}))
    assert _run(objects) == 2
    assert "produced.json: requirements[0].quote is missing" in capsys.readouterr().out


def test_baseline_then_deleted_items(capsys: pytest.CaptureFixture[str]) -> None:
    objects = _corpus(shop=(EXPECTED, PRODUCED))
    assert _run(objects, "--baseline") == 2  # no baseline yet
    assert "No baseline" in capsys.readouterr().out
    assert _run(objects, "--write-baseline") == 0
    assert "corpus/baseline.json" in objects.objects
    assert _run(objects, "--baseline") == 0
    # One deleted item is not a regression (S5: more than one item).
    objects.put_json("corpus/shop/produced.json", _without(PRODUCED, "FR-5"))
    assert _run(objects, "--baseline") == 0
    # Two deleted items are.
    objects.put_json("corpus/shop/produced.json", _without(PRODUCED, "FR-4", "FR-5"))
    capsys.readouterr()
    assert _run(objects, "--baseline") == 1
    out = capsys.readouterr().out
    assert "shop: recall:1.000->0.600" in out and "total: recall:1.000->0.600" in out


def test_one_invented_item_is_a_regression(capsys: pytest.CaptureFixture[str]) -> None:
    objects = _corpus(shop=(EXPECTED, PRODUCED))
    assert _run(objects, "--write-baseline") == 0
    invented = {"id": None, "quote": "Shipping is always free", "actor": "Customer"}
    more = {**PRODUCED, "requirements": [*PRODUCED["requirements"], invented]}
    objects.put_json("corpus/shop/produced.json", more)
    capsys.readouterr()
    assert _run(objects, "--baseline") == 1
    assert "invented_as_stated:0.000->1.000" in capsys.readouterr().out


def test_a_report_never_changes_the_baseline() -> None:
    objects = _corpus(shop=(EXPECTED, PRODUCED))
    assert _run(objects, "--write-baseline") == 0
    before = objects.objects["corpus/baseline.json"]
    objects.put_json("corpus/shop/produced.json", _without(PRODUCED, "FR-4", "FR-5"))
    assert _run(objects) == 0 and _run(objects, "--baseline") == 1
    assert objects.objects["corpus/baseline.json"] == before


def test_a_baseline_is_written_for_every_set_only(capsys: pytest.CaptureFixture[str]) -> None:
    objects = _corpus(shop=(EXPECTED, PRODUCED), bank=(EXPECTED, PRODUCED))
    assert _run(objects, "--set", "shop", "--write-baseline") == 2
    assert "corpus/baseline.json" not in objects.objects


def test_set_picks_sets_and_compares_only_them(capsys: pytest.CaptureFixture[str]) -> None:
    objects = _corpus(shop=(EXPECTED, PRODUCED), bank=(EXPECTED, PRODUCED))
    assert _run(objects, "--write-baseline") == 0
    objects.put_json("corpus/bank/produced.json", _without(PRODUCED, "FR-4", "FR-5"))
    capsys.readouterr()
    assert _run(objects, "--set", "shop", "--baseline") == 0
    out = capsys.readouterr().out
    assert "shop" in out and "bank" not in out
    assert _run(objects, "--set", "nowhere") == 2


def test_a_corpus_with_nothing_produced_yet_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    objects = _corpus(shop=(EXPECTED, None))
    assert _run(objects) == 0
    out = capsys.readouterr().out
    assert "shop | no produced.json yet" in out
    assert "total" not in out  # nothing to add up
    assert _run(objects, "--write-baseline") == 2  # nothing to save
    assert "Nothing to save or compare" in capsys.readouterr().out
