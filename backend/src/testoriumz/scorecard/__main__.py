"""`python -m testoriumz.scorecard` (decision 0002, S1 and S5).

    python -m testoriumz.scorecard [--set NAME ...] [--baseline | --write-baseline]
    python -m testoriumz.scorecard --check-corpus

Exit codes: 0 fine; 1 a regression, or problems found by --check-corpus; 2 the command
could not score (bad files, no baseline, unknown set, wrong options).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from testoriumz.config import Settings
from testoriumz.scorecard.corpus import (
    Objects,
    VocabKeys,
    check_corpus,
    find_sets,
    load_set,
    load_vocab_keys,
    read_json,
)
from testoriumz.scorecard.report import Row, baseline_of, compare, measure_set, render, total_row

VOCAB_DATA = Path(__file__).resolve().parent.parent / "vocab" / "data"
BASELINE_FILE = "baseline.json"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m testoriumz.scorecard")
    parser.add_argument("--set", action="append", dest="sets", metavar="NAME")
    parser.add_argument("--check-corpus", action="store_true")
    gate = parser.add_mutually_exclusive_group()
    gate.add_argument("--baseline", action="store_true", help="compare with the saved baseline")
    gate.add_argument("--write-baseline", action="store_true", help="save these numbers")
    return parser


def _check(objects: Objects, prefix: str, vocab: VocabKeys) -> int:
    found = check_corpus(objects, prefix, vocab=vocab)
    if not found:
        print(f"No document sets under {prefix}")
        return 1
    for name, problems in found.items():
        print(f"{name}: OK" if not problems else "\n".join(f"{name}: {p}" for p in problems))
    return 1 if any(found.values()) else 0


def main(
    argv: list[str],
    *,
    objects: Objects | None = None,
    settings: Settings | None = None,
    vocab: VocabKeys | None = None,
) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0) and 2
    settings = settings or Settings()
    if objects is None:
        from testoriumz.storage.s3 import ObjectStore

        objects = ObjectStore.from_settings(settings)
    vocab = load_vocab_keys(VOCAB_DATA) if vocab is None else vocab
    prefix = settings.scorecard_corpus_prefix

    if args.check_corpus:
        return _check(objects, prefix, vocab)
    if args.write_baseline and args.sets:
        print("A baseline covers every set: run --write-baseline without --set.")
        return 2

    names = find_sets(objects, prefix)
    if not names:
        print(f"No document sets under {prefix}")
        return 2
    unknown = sorted(set(args.sets or []) - set(names))
    if unknown:
        print(f"No such set: {', '.join(unknown)}")
        return 2
    rows: list[Row] = []
    problems: list[str] = []
    for name in args.sets or names:
        expected, produced, found = load_set(objects, prefix, name, vocab=vocab)
        problems += [f"{name}: {p}" for p in found]
        if found or expected is None:
            continue
        if produced is None:
            rows.append(Row(name, note="no produced.json yet"))
        else:
            rows.append(
                measure_set(name, expected, produced, overlap=settings.scorecard_word_overlap)
            )
    if problems:
        print("\n".join(problems))
        print("Fix these files first (python -m testoriumz.scorecard --check-corpus).")
        return 2

    scored = [r for r in rows if not r.note]
    total = total_row(scored) if scored else None
    print(render(rows, total, settings.scorecard_targets))

    baseline_key = f"{prefix}{BASELINE_FILE}"
    if total is None:
        if args.write_baseline or args.baseline:
            print("Nothing to save or compare: no set has a produced.json yet.")
            return 2
        return 0
    if args.write_baseline:
        data = json.dumps(baseline_of(rows, total), indent=2, sort_keys=True)
        objects.put(baseline_key, data.encode(), "application/json")
        print(f"Baseline written to {baseline_key}.")
        return 0
    if args.baseline:
        if baseline_key not in objects.list_keys(baseline_key):
            print(f"No baseline at {baseline_key}: run --write-baseline first.")
            return 2
        saved, broken = read_json(objects, baseline_key)
        if broken or not isinstance(saved, dict):
            print(f"The baseline at {baseline_key} is not valid JSON.")
            return 2
        found_regressions = compare(
            saved, rows, None if args.sets else total, settings.scorecard_tolerance
        )
        if found_regressions:
            print("Regressions:\n" + "\n".join(found_regressions))
            return 1
        print("No regressions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
