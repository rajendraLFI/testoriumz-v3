# BRD End-to-End Flow (22-phase model): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close every gap in the 22-phase model (BRD → requirements → use cases →
acceptance criteria → test ideas → test cases → test data → planning → execution →
defects → reports → gap analysis, plus change handling, governance and measurement). Ship it
in ten stages; the testing team can start testing after each one.

**Architecture:**
- **Python `ai-service` owns understanding and authoring** (phases 1–14): it already
  covers phases 3, 5–8, 10 and 11.
- **Node owns execution and everything after it** (phases 15–19).
- **Phases 20–22 cut across both sides.**

Python never writes to Node's database: Node pulls through the signed `/v2` proxy. Each new
behaviour is a **pure function with unit tests**, plus a thin adapter that reads and writes
tables.

**Tech Stack:**
- Python: 3.14, FastAPI, SQLAlchemy 2 + Alembic, Celery/Redis, Gemini via `llm/provider.py`,
  pytest (`asyncio_mode=auto`), uv, ruff, strict mypy.
- Node: Express 5, Drizzle/Postgres, Playwright, React 19 + TanStack Query, Vitest, pnpm.

**Spec (read these with the plan):**
- Shareable page "BRD to defect phases": https://claude.ai/artifact/DpUiy9Lh6wjUM8HPHbg896
  (the 22-phase model).
- `TZ V3/qa-agentic-qa-requirements-discovery-spec.md` (the target spec).
- `C:\Users\edlar\Downloads\TestoriumZ V3 – Understanding of the Jira Backlog (TZV3).docx`.
- `docs/superpowers/plans/2026-12-11-brd-v3-end-to-end.md` (**the "Node plan"**). This plan
  reuses its Stages 1–7 tasks and amends two of its decisions (see §3).
- `docs/superpowers/plans/2026-12-11-document-extraction-flow.md` and
  `2026-12-11-document-to-test-cases-flow.md`. This plan **supersedes their stage lists**.

---

## 1. Is the 22-phase model the right approach? Yes, but it has known issues

It is the better approach, because it is the only one that covers the TZV3 chain end to end
(BR → UC → AC → TC → Data → Run → Defect → Report) and also keeps the spec's safety rules
(proof, a person decides, no silent changes, measured quality).

It is **not** free of issues. Each known issue is listed here with the place where this plan
deals with it, so none of them is hidden:

| # | Known issue | Risk if ignored | Handled in |
|---|---|---|---|
| K1 | Phase statuses on the page came from reading the code, not from running it | A "built" phase may have bugs | S0 scorecard + every stage's tester checklist |
| K2 | Python's evaluation is parked, so there are no accuracy numbers | No proof that changes help | **S0** (built first) |
| K3 | Customer BRDs are sent to Gemini unmasked | Privacy/compliance breach | **S1** |
| K4 | Masking could break proof checks: the AI quotes `«EMAIL_x»` and code checks quotes against the original | Facts rejected | S1: answers are **unmasked before** code checks |
| K5 | Node silently writes heals into approved tests (`orchestrator.ts:6449`, `:6479`) | Approved test no longer what was approved | **S4** |
| K6 | Bug: heal memory looks up `errorContext = selector` (`:6424`) but stores `"Selector drift: " + selector` (`:6428`), so it is never reused | Memory table grows; `timesReused` stays 0 | **S4 Task 4.1** |
| K7 | Node plan D5 files defects automatically; the model needs drafts | Jira noise from flaky tests | **S4** (amends D5) |
| K8 | Python marks delivery to Node "parked" | Stage S2 blocked | Node plan Task 2.0 (decision 0078) |
| K9 | "Binding" has no meaning yet: Node runs plain-English steps with an AI runner | Gherkin "bound/unbound" would be guesswork | **S6**: defined from the runner's real abilities |
| K10 | Decision 0013 forbids hard-coded content rules | A vague-word list would break it | S5 uses the **existing** `testable/atomic` verdicts, not a word list |
| K11 | One BRD takes ~53 min; document sets add files | Slow feedback | S8 reuses the fast path; S0 records time as a metric |
| K12 | The spec's 100 questions are unanswered | Rework | Each stage's decision record answers only its own questions |
| K13 | Gherkin parser: there is no Node package (no new npm deps rule) and Python would need a new dependency | Blocked export | S6: own small structural checker, no new dependency |
| K14 | **Embeddings also send document text to Gemini.** `GeminiProvider.embed` is reached by unwrapping the provider in 4 places (`llm_worker.py:93`, `s08_validate/tasks.py:605`, `requirements/tasks.py:657`, `main.py:66`); `generate` is not the only path | Masking only `generate` leaks chunk text, and a wrapper breaks the unwrap, which silently turns embeddings off | **S1 Task 1.3**: one `embedder_of()` helper; embeddings masked too (verified 2026-12-11) |

---

## 2. Global Constraints

- **Python** (`python/ai-service/CLAUDE.md`):
  - Design first. Write a decision record in `docs/decisions/` and get **user approval
    before any Python code** in that stage.
  - **No git commands** in `python/` without explicit permission.
  - Code must pass `uv run ruff check`, `uv run ruff format --check`, strict `uv run mypy`
    and `uv run pytest`.
- **Python conventions** (verified):
  - IDs are `new_id()` (UUIDv7). Every row carries `tenant_id` and `project_id`. Timestamps
    are `DateTime(timezone=True)`, set by the app.
  - Enum columns use `CheckConstraint(_in(...))`. FKs use `_fk()` (`ondelete="RESTRICT"`).
  - Routers have no prefix and full paths on each route. Every route takes `ContextDep` and
    `SessionDep`. Errors use `ConflictError` / `NotFoundError`.
  - Alembic revisions are numbered: the latest is `0048`, so the next is `0049`.
- **Python vocabularies:** content vocab stays in JSON under `vocab/` or module config files,
  loaded by `load_vocab` / `load_requirement_kinds` (decisions 0013, 0063, 0069).
- **Node:**
  - pnpm only. Code must run on Node v22.
  - **No new npm dependencies.**
  - Every new `/projects/...` route gets an `openapi.yaml` entry + codegen, and a
    `POLICY` rule in `lib/auth/policy.ts`.
  - Schema indexes are declared in `lib/db/src/schema/`. The next migration after the Node
    plan's 0081–0084 is **0085**.
  - Error-path writes are wrapped with `lib/bestEffort.ts`.
- **Python never writes to Node's database.**
- **Commits:** imperative subjects. Commit only when the user asks: the "Checkpoint" steps
  below mark where a commit would go.
- **The S0 scorecard is re-run at the end of every Python stage.** A stage that lowers any
  tracked metric beyond the tolerance is not done.

---

## 3. Decisions (raise disagreement before the stage that uses them)

| # | Decision | Amends |
|---|---|---|
| N1 | Defects created by a run are **drafts** (`status="draft"`). A person confirms them (`open`) or dismisses them (`dismissed`). Only confirmed defects go to Jira. | Node plan **D5** |
| N2 | **Manual** runs of approved cases start at once. **Scheduled** runs need an approved run plan, and editing the schedule clears the approval. | Node plan **D2** (adds to it) |
| N3 | Heal mode per project: `auto` (today's behaviour) or `propose`. The default is `propose` for `source="brd_v2"` cases and `auto` for all others, so existing projects see no change. In `propose` mode the current run may still use the healed selector, marked `auto_healed` (visible, not silent), but the stored test changes only when a person accepts. | new |
| N4 | Privacy masking is **off by default** until the S0 scorecard shows no loss. It then becomes default-on. | new |
| N5 | Quality (is the requirement clear and testable?) and confidence (did we extract it correctly?) are separate scores. `testable`, `atomic` and `business_language` feed quality. `faithful` and `obligation_kept` feed confidence. | new |
| N6 | Test-idea selection is a Python setting, `tc_idea_selection`, default `False`, so today's behaviour is kept until the testers switch it on. | new |
| N7 | A step's binding status is computed **in Node**, because only Node knows what its runner can do. | new |

---

## 4. Stage overview

| Stage | Phases | Owner | Testers get | Size |
|---|---|---|---|---|
| **S0** Measure | 22 | Python scripts | Accuracy scorecard on 5 real BRDs | 1–2 wk |
| **S1** Privacy | 2 | Python | No personal data or secrets reach Gemini | 1 wk |
| **S2** Delivery + data | 13, 14 | Node (+Python 0078) | Approved Python cases + draft data in Node, runnable | 2 wk (Node plan S1–S2) |
| **S3** Test Lab | 15 | Node | Folders, schedules, approved run plans, Teams | 2 wk (Node plan S3 + new) |
| **S4** Safe healing + draft defects | 16, 17 | Node | Heal proposals, draft defects, flaky flag | 2 wk |
| **S5** Questions + quality | 9 | Python + Node UI | Findings, quality score, question pack, answers | 2–3 wk |
| **S6** Test ideas + Gherkin + bindings | 12, 13 | Python + Node | Pick ideas, `.feature` export, unbound never passes | 2–3 wk |
| **S7** Reports, gaps, change flags | 18, 19, 20 | Node | Reports, BRD-vs-execution gaps, stale tests | 2 wk (Node plan S5–S6 + new) |
| **S8** Document sets + section purpose + types v5 | 1, 4, 6, 8 | Python | Several files per project, section reasons, finer types | 3–4 wk |
| **S9** Governance | 21 | Python + Node | Two-person approval, waivers with expiry, audit export | 2 wk |

The Node plan's **Stage 7 (navigation and roles)** can ship any time after S3.

---

# STAGE S0: Quality measurement (phase 22)

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R0.1 | Testers write reference answers for **5 real BRDs**, using `docs/cross-cutting/reference-set-template.md` | 5 CSV files exist, each reviewed by a second tester |
| R0.2 | One command scores every document | `scorecard.py manifest.json` prints one table: document × metric |
| R0.3 | A saved baseline | `--save-baseline base.json` writes the current numbers |
| R0.4 | A regression gate | `--baseline base.json` exits 1 when a metric drops by more than `--tolerance` (default 0.02) |
| R0.5 | Targets agreed | Decision 0079 records the targets (proposed: recall ≥0.90, precision ≥0.85, unsupported share ≤0.05) |

## Code implementation

### Task 0.1: Decision record 0079 (gate)

**Files:** Create `python/ai-service/docs/decisions/0079-scorecard-gate.md`

- [ ] **Step 1:** Write the decision. Include:
  - the 5 documents and who annotates them;
  - the metrics (from `compare_reference.compare`: `requirements.recall`,
    `requirements.precision`, `item_type.accuracy`, `parents.accuracy`, `scope.accuracy`,
    `unsupported.share`);
  - the tolerance, and where the baseline file lives
    (`python/ai-service/docs/evaluation/baseline.json`);
  - that the gate runs at the end of every stage.
- [ ] **Step 2:** Get user approval. Do not start Task 0.2 before it.

### Task 0.2: Scorecard script

**Files:**
- Create: `python/ai-service/scripts/scorecard.py`
- Test: `python/ai-service/tests/test_scorecard.py`

**Interfaces:**
- Consumes `compare_reference.read_rows(path)` and `compare_reference.compare(rows, export) -> dict`
  (`scripts/compare_reference.py`). Verified: `read_rows(path: Path) -> list[dict[str, str]]`
  is at `:197`, and `compare(rows, export: dict) -> dict` is at `:104`.
- Produces:
  - `metrics(result: dict) -> dict[str, float]`
  - `regressions(now: dict[str, dict[str, float]], base: dict[str, dict[str, float]], tolerance: float) -> list[str]`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_scorecard.py
import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "scorecard", Path(__file__).parents[1] / "scripts" / "scorecard.py"
)
assert _SPEC and _SPEC.loader
sc = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sc)


def test_metrics_reads_nested_values() -> None:
    result = {
        "requirements": {"recall": 0.9, "precision": 0.8},
        "item_type": {"accuracy": 0.7},
        "parents": {"accuracy": 0.6},
        "scope": {"accuracy": 0.5},
        "unsupported": {"share": 0.1},
    }
    assert sc.metrics(result) == {
        "recall": 0.9, "precision": 0.8, "item_type": 0.7,
        "parents": 0.6, "scope": 0.5, "unsupported_share": 0.1,
    }


def test_missing_values_are_skipped() -> None:
    assert sc.metrics({"requirements": {"recall": 1.0}}) == {"recall": 1.0}


def test_regression_when_higher_is_better_drops() -> None:
    base = {"doc1": {"recall": 0.90}}
    now = {"doc1": {"recall": 0.85}}
    assert sc.regressions(now, base, 0.02) == ["doc1 recall 0.900 -> 0.850"]


def test_regression_when_lower_is_better_rises() -> None:
    base = {"doc1": {"unsupported_share": 0.02}}
    now = {"doc1": {"unsupported_share": 0.08}}
    assert sc.regressions(now, base, 0.02) == ["doc1 unsupported_share 0.020 -> 0.080"]


def test_small_moves_within_tolerance_pass() -> None:
    base = {"doc1": {"recall": 0.90, "unsupported_share": 0.02}}
    now = {"doc1": {"recall": 0.89, "unsupported_share": 0.03}}
    assert sc.regressions(now, base, 0.02) == []


def test_new_document_is_not_a_regression() -> None:
    assert sc.regressions({"doc2": {"recall": 0.1}}, {}, 0.02) == []
```

- [ ] **Step 2: Run it and expect it to fail.**
  `cd python/ai-service; uv run pytest tests/test_scorecard.py -v` should fail with
  `FileNotFoundError` (the script does not exist yet).

- [ ] **Step 3: Write the implementation**

```python
# scripts/scorecard.py
"""Score every reference document and compare with a saved baseline (decision 0079).

Usage:
    scorecard.py manifest.json [--baseline base.json] [--save-baseline base.json]
                               [--tolerance 0.02]

manifest.json: [{"name": "doc1", "reference": "doc1.csv", "export": "doc1.json"}, ...]
Paths in the manifest are relative to the manifest file.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
import compare_reference as cr  # noqa: E402

# metric name -> (section, key) inside compare_reference.compare() output
HIGHER_IS_BETTER: dict[str, tuple[str, str]] = {
    "recall": ("requirements", "recall"),
    "precision": ("requirements", "precision"),
    "item_type": ("item_type", "accuracy"),
    "parents": ("parents", "accuracy"),
    "scope": ("scope", "accuracy"),
}
LOWER_IS_BETTER: dict[str, tuple[str, str]] = {
    "unsupported_share": ("unsupported", "share"),
}


def metrics(result: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for name, (section, key) in {**HIGHER_IS_BETTER, **LOWER_IS_BETTER}.items():
        value = result.get(section, {}).get(key)
        if isinstance(value, (int, float)):
            out[name] = float(value)
    return out


def regressions(
    now: dict[str, dict[str, float]],
    base: dict[str, dict[str, float]],
    tolerance: float,
) -> list[str]:
    found: list[str] = []
    for doc, values in sorted(now.items()):
        before = base.get(doc)
        if before is None:
            continue
        for name, value in sorted(values.items()):
            old = before.get(name)
            if old is None:
                continue
            worse = (old - value) if name in HIGHER_IS_BETTER else (value - old)
            if worse > tolerance:
                found.append(f"{doc} {name} {old:.3f} -> {value:.3f}")
    return found


def score(manifest_path: Path) -> dict[str, dict[str, float]]:
    root = manifest_path.parent
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    table: dict[str, dict[str, float]] = {}
    for entry in entries:
        rows = cr.read_rows(root / entry["reference"])
        export = json.loads((root / entry["export"]).read_text(encoding="utf-8"))
        table[entry["name"]] = metrics(cr.compare(rows, export))
    return table


def _print(table: dict[str, dict[str, float]]) -> None:
    names = [*HIGHER_IS_BETTER, *LOWER_IS_BETTER]
    print("document".ljust(24) + "".join(n.rjust(18) for n in names))
    for doc, values in table.items():
        cells = "".join(
            (f"{values[n]:.3f}" if n in values else "-").rjust(18) for n in names
        )
        print(doc.ljust(24) + cells)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--save-baseline", type=Path)
    parser.add_argument("--tolerance", type=float, default=0.02)
    args = parser.parse_args()

    table = score(args.manifest)
    _print(table)
    if args.save_baseline:
        args.save_baseline.write_text(json.dumps(table, indent=2), encoding="utf-8")
    if args.baseline:
        base = json.loads(args.baseline.read_text(encoding="utf-8"))
        bad = regressions(table, base, args.tolerance)
        for line in bad:
            print("REGRESSION", line)
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the tests and the checks, and expect them to pass.**
  `uv run pytest tests/test_scorecard.py -v; uv run ruff check scripts/scorecard.py; uv run mypy scripts/scorecard.py`
- [ ] **Step 5: Produce the first baseline.**
  - For each of the 5 documents, run the pipeline and save `GET /requirement-sets/{id}/export?format=json`.
  - Write `docs/evaluation/manifest.json`.
  - Run `uv run python scripts/scorecard.py docs/evaluation/manifest.json --save-baseline docs/evaluation/baseline.json`.
- [ ] **Step 6: Checkpoint.** Show the user the first scorecard. (Python: no git without
  permission.)

**Testers check (S0):**
- Every reference CSV has been reviewed by two people.
- The scorecard prints numbers for all 5 documents.
- Deliberately deleting a row from an export makes recall drop and `--baseline` exit 1.

---

# STAGE S1: Privacy mask (phase 2)

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R1.1 | Emails, phone numbers, card numbers (Luhn-valid), IBANs and `password/secret/api key/token: value` pairs are replaced before **every** Gemini call | A prompt captured by a test provider contains no original value |
| R1.2 | Placeholders are stable: the same value always gives the same placeholder (`«EMAIL_3f2a9c»`), so the answer cache keeps working | Same input twice → same masked prompt |
| R1.3 | Answers are unmasked **before** code checks, so quotes still match the original document | An extraction quote containing a placeholder comes back with the original value |
| R1.4 | Business values are never masked: amounts, dates, requirement IDs, percentages | `₹50,000`, `2026-12-11`, `FT-012` and `99.9%` pass through unchanged |
| R1.5 | Switchable: `AI_SERVICE_PRIVACY_MASK` (default off, N4) | Off → prompts unchanged |
| R1.6 | A count of masked values by kind is logged per call (never the values themselves) | The `llm.masked` log line shows counts only |

## Code implementation

### Task 1.1: Decision record 0080 (gate)

**Files:** Create `python/ai-service/docs/decisions/0080-privacy-mask-before-llm.md`

- [ ] **Step 1:** Record the following. Then get user approval.
  - **Format rules are not content rules.** Decision 0013 forbids content rules; these are
    format rules (the shape of an email or a card number), so they do not conflict.
  - **The wrapper order:** `MaskingProvider(CachedProvider(GeminiProvider))`. Masking sits
    outside the cache, so the cache stores only masked text.
  - **Default off**, until the S0 scorecard shows no loss.

### Task 1.2: Pure masker

**Files:**
- Create: `python/ai-service/src/ai_service/llm/redact.py`
- Test: `python/ai-service/tests/test_redact.py`

**Interfaces:**
- Produces `class Masker`, with:
  - `mask(text: str) -> str`
  - `unmask(text: str) -> str`
  - `counts() -> dict[str, int]`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_redact.py
from ai_service.llm.redact import Masker


def test_email_is_masked_and_restored() -> None:
    m = Masker(salt="t1")
    masked = m.mask("Contact john.doe@bank.com for access.")
    assert "john.doe@bank.com" not in masked
    assert "«EMAIL_" in masked
    assert m.unmask(masked) == "Contact john.doe@bank.com for access."


def test_same_value_same_placeholder_across_maskers() -> None:
    a = Masker(salt="t1").mask("x a@b.com")
    b = Masker(salt="t1").mask("x a@b.com")
    assert a == b


def test_luhn_valid_card_masked_invalid_kept() -> None:
    m = Masker(salt="t1")
    assert "«CARD_" in m.mask("Card 4111 1111 1111 1111 is test.")
    assert "4111 1111 1111 1112" in m.mask("Ref 4111 1111 1111 1112 here.")


def test_secret_value_masked_label_kept() -> None:
    m = Masker(salt="t1")
    out = m.mask("api_key: sk_live_ABCDEF123456")
    assert out.startswith("api_key: «SECRET_")
    assert "sk_live" not in out


def test_phone_masked() -> None:
    assert "«PHONE_" in Masker(salt="t1").mask("Call +91 98765 43210 now")


def test_business_values_untouched() -> None:
    text = "FT-012: limit ₹50,000 per day from 2026-12-11, uptime 99.9%, ref 1,00,000."
    assert Masker(salt="t1").mask(text) == text


def test_counts_by_kind() -> None:
    m = Masker(salt="t1")
    m.mask("a@b.com c@d.com +91 98765 43210")
    assert m.counts() == {"EMAIL": 2, "PHONE": 1}


def test_unmask_ignores_unknown_placeholder() -> None:
    assert Masker(salt="t1").unmask("«EMAIL_000000»") == "«EMAIL_000000»"
```

- [ ] **Step 2: Run it and expect it to fail.**
  `uv run pytest tests/test_redact.py -v` should fail with `ModuleNotFoundError: ai_service.llm.redact`.

- [ ] **Step 3: Write the implementation**

```python
# src/ai_service/llm/redact.py
"""Mask personal data and secrets before text leaves for the model (decision 0080).

Format rules only (shapes of emails, cards, keys), never content rules (decision 0013).
Placeholders are a salted hash of the value, so the same value always gets the same
placeholder and the answer cache keeps working.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass


def _luhn_ok(raw: str) -> bool:
    digits = [int(c) for c in raw if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def _phone_ok(raw: str) -> bool:
    return 10 <= sum(c.isdigit() for c in raw) <= 15


@dataclass(frozen=True)
class _Rule:
    kind: str
    pattern: re.Pattern[str]
    group: int = 0
    check: Callable[[str], bool] | None = None


_RULES: tuple[_Rule, ...] = (
    _Rule(
        "SECRET",
        re.compile(
            r"(?i)\b(?:password|passwd|pwd|secret|api[_ -]?key|access[_ -]?key|token)"
            r"\s*[:=]\s*(\S{6,})"
        ),
        group=1,
    ),
    _Rule("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    _Rule("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")),
    _Rule("CARD", re.compile(r"\b(?:\d[ -]?){12,18}\d\b"), check=_luhn_ok),
    _Rule("PHONE", re.compile(r"(?<![\w.])\+?\d[\d ()-]{8,}\d(?![\w.])"), check=_phone_ok),
)


class Masker:
    def __init__(self, salt: str) -> None:
        self._salt = salt
        self._back: dict[str, str] = {}
        self._counts: Counter[str] = Counter()

    def _placeholder(self, kind: str, value: str) -> str:
        digest = hashlib.sha256(f"{self._salt}\x00{value}".encode()).hexdigest()
        size = 6
        while True:
            ph = f"«{kind}_{digest[:size]}»"
            if self._back.get(ph, value) == value:
                self._back[ph] = value
                return ph
            size += 2

    def mask(self, text: str) -> str:
        for rule in _RULES:

            def repl(m: re.Match[str], rule: _Rule = rule) -> str:
                value = m.group(rule.group)
                if rule.check is not None and not rule.check(value):
                    return m.group(0)
                self._counts[rule.kind] += 1
                ph = self._placeholder(rule.kind, value)
                if rule.group == 0:
                    return ph
                start, end = m.span(rule.group)
                whole = m.group(0)
                base = m.start(0)
                return whole[: start - base] + ph + whole[end - base :]

            text = rule.pattern.sub(repl, text)
        return text

    def unmask(self, text: str) -> str:
        for ph, value in self._back.items():
            if ph in text:
                text = text.replace(ph, value)
        return text

    def counts(self) -> dict[str, int]:
        return dict(self._counts)
```

- [ ] **Step 4: Run it and expect it to pass.**
  `uv run pytest tests/test_redact.py -v`. If `test_business_values_untouched` fails on the
  `1,00,000` or date pattern, tighten `_phone_ok`. Do not weaken the test.
- [ ] **Step 5:** `uv run ruff check src/ai_service/llm/redact.py; uv run mypy src/ai_service/llm/redact.py`

### Task 1.3: Masking provider wrapper

**Files:**
- Create: `python/ai-service/src/ai_service/llm/masking.py`
- Modify:
  - `python/ai-service/src/ai_service/jobs/llm_worker.py:82` (`_provider()`)
  - `python/ai-service/src/ai_service/config.py` (add a setting next to `llm_answer_cache`, `:124`)
- Test: `python/ai-service/tests/test_masking_provider.py`

**Interfaces:**
- Consumes:
  - `LlmProvider.generate[T: BaseModel](*, model, system, prompt, schema, tenant_id, timeout_seconds=None, thinking=None) -> LlmResult[T]` (`llm/provider.py:92`)
  - `LlmResult(parsed, model, usage, raw_text)` (`provider.py:79`)
- Produces `MaskingProvider(inner: LlmProvider, salt: str)`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_masking_provider.py
from typing import Any

from pydantic import BaseModel

from ai_service.llm.masking import MaskingProvider
from ai_service.llm.provider import LlmResult, LlmUsage


class Quote(BaseModel):
    quote: str
    items: list[str]


class Echo:
    """Fake inner provider: records the prompt and quotes it back."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate(self, *, model: str, system: str, prompt: str, schema: Any,
                       tenant_id: str, timeout_seconds: float | None = None,
                       thinking: str | None = None) -> LlmResult[Any]:
        self.prompts.append(system + "\n" + prompt)
        parsed = schema(quote=prompt, items=[prompt])
        return LlmResult(parsed=parsed, model=model, usage=LlmUsage(), raw_text=prompt)


async def test_prompt_masked_answer_unmasked() -> None:
    inner = Echo()
    p = MaskingProvider(inner, salt="tenant")
    r = await p.generate(model="m", system="sys", prompt="mail a@b.com", schema=Quote,
                         tenant_id="t")
    assert "a@b.com" not in inner.prompts[0]
    assert r.parsed.quote == "mail a@b.com"
    assert r.parsed.items == ["mail a@b.com"]
    assert r.raw_text == "mail a@b.com"
```

> Verified: `LlmUsage` fields all have defaults (`provider.py:55`), and `LlmResult` is a
> dataclass with `raw_text` defaulting to `""` (`provider.py:79`), so `LlmUsage()` works.

- [ ] **Step 2: Run it and expect it to fail.**
  `uv run pytest tests/test_masking_provider.py -v` should fail with `ModuleNotFoundError`.

- [ ] **Step 3: Write the implementation**

```python
# src/ai_service/llm/masking.py
"""Provider wrapper: mask before the call, unmask the answer before code checks (0080)."""

from __future__ import annotations

from typing import Any

import structlog
from pydantic import BaseModel

from ai_service.llm.provider import LlmProvider, LlmResult
from ai_service.llm.redact import Masker

log = structlog.get_logger(__name__)  # same style as llm/provider.py:26


def _unmask_value(value: Any, masker: Masker) -> Any:
    if isinstance(value, str):
        return masker.unmask(value)
    if isinstance(value, list):
        return [_unmask_value(v, masker) for v in value]
    if isinstance(value, dict):
        return {k: _unmask_value(v, masker) for k, v in value.items()}
    return value


class MaskingProvider:
    def __init__(self, inner: LlmProvider, salt: str) -> None:
        self.inner = inner
        self.masker = Masker(salt=salt)

    async def generate[T: BaseModel](
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: type[T],
        tenant_id: str,
        timeout_seconds: float | None = None,
        thinking: str | None = None,
    ) -> LlmResult[T]:
        before = self.masker.counts()
        masked_system = self.masker.mask(system)
        masked_prompt = self.masker.mask(prompt)
        after = self.masker.counts()
        added = {k: v - before.get(k, 0) for k, v in after.items() if v != before.get(k, 0)}
        if added:
            log.info("llm.masked", counts=added, tenant_id=tenant_id)
        result = await self.inner.generate(
            model=model, system=masked_system, prompt=masked_prompt, schema=schema,
            tenant_id=tenant_id, timeout_seconds=timeout_seconds, thinking=thinking,
        )
        parsed = schema.model_validate(
            _unmask_value(result.parsed.model_dump(mode="python"), self.masker)
        )
        return LlmResult(
            parsed=parsed, model=result.model, usage=result.usage,
            raw_text=self.masker.unmask(result.raw_text),
        )
```

> Use the logger the codebase already uses (check `provider.py:259`, `"llm.call"`). Switch
> `structlog` to that if it differs.

- [ ] **Step 4: Mask embeddings too, and replace the four unwrap sites.**

  These facts were verified in the code on 2026-12-11:
  - `_provider()` (`llm_worker.py:82-90`) returns `LlmProvider | None`. It returns `None`
    when there is no API key.
  - Embeddings are reached by **unwrapping** the provider:
    `inner = provider.inner if isinstance(provider, CachedProvider) else provider`, then
    `inner if isinstance(inner, GeminiProvider) else None`.
  - This happens at `llm_worker.py:93` (`_embedder`), `s08_validate/tasks.py:605` and
    `requirements/tasks.py:657`.
  - The search API builds its own `GeminiProvider` at `main.py:66`.

  So a plain outer wrapper would make every one of these return `None` and **silently turn
  embeddings off**. Embeddings also send chunk text, so they must be masked as well.

  - Add `embed()` to `MaskingProvider`. It masks each text before calling the inner
    embedder. The `Embedder` protocol signature is
    `embed(*, model, texts, task_type, dimensions, tenant_id) -> list[list[float]]`
    (`provider.py:87`). Add a test that the fake inner embedder receives masked text.

```python
    async def embed(self, *, model: str, texts: list[str], task_type: str,
                    dimensions: int, tenant_id: str) -> list[list[float]]:
        if self.embedder is None:
            raise RuntimeError("no embedder behind this provider")
        return await self.embedder.embed(
            model=model, texts=[self.masker.mask(t) for t in texts],
            task_type=task_type, dimensions=dimensions, tenant_id=tenant_id,
        )
```

  - Give the constructor an extra `embedder: Embedder | None = None` argument
    (`__init__(self, inner, salt, embedder=None)`).
  - Create `llm/unwrap.py` with one helper, and use it at all four sites in place of the
    `isinstance` lines:

```python
def embedder_of(provider: object | None) -> Embedder | None:
    """The object to embed with: a MaskingProvider masks, a GeminiProvider embeds raw."""
    if isinstance(provider, MaskingProvider):
        return provider if provider.embedder is not None else None
    if isinstance(provider, CachedProvider):
        return embedder_of(provider.inner)
    return provider if isinstance(provider, GeminiProvider) else None
```

  - Write `tests/test_unwrap.py` with four cases: `None`, a bare Gemini provider,
    `Cached(Gemini)`, and `Masking(Cached(Gemini))`. Use simple stand-ins for the provider
    classes in the test.
  - Wire it into `_provider()`, keeping its `None` path:

```python
    provider = CachedProvider(gemini, settings) if settings.llm_answer_cache else gemini
    if settings.privacy_mask:
        provider = MaskingProvider(provider, salt=settings.privacy_mask_salt or "default",
                                   embedder=gemini)
    return provider
```

  - `main.py:66` (search): when `settings.privacy_mask` is on, wrap the search embedder
    the same way, as `MaskingProvider(embedder, salt, embedder=embedder)`. Search queries
    are then masked too, and they match the masked chunk vectors.
  - Add to `Settings`: `privacy_mask: bool = False` (next to `llm_answer_cache`, `:124`)
    and `privacy_mask_salt: str = ""`.
  - **Changing `privacy_mask` changes stored vectors.** The chunk text that gets embedded
    is different, so the embedding cache entries stop matching and documents are
    re-embedded on their next run. Record this in decision 0080.
- [ ] **Step 5: Run the tests and the checks, and expect them to pass.**
  `uv run pytest -q; uv run ruff check; uv run mypy`
- [ ] **Step 6:** Run the S0 scorecard with `AI_SERVICE_PRIVACY_MASK=true`.
  - If there is no regression, propose flipping the default to `True` (N4).
- [ ] **Step 7: Checkpoint.**

**Testers check (S1):**
- Upload a BRD seeded with fake emails, phone numbers, a test card number (4111…) and
  `api_key: …`.
- Extracted requirements still show the **original** text with valid proof.
- Logs show `llm.masked` with counts and no values.
- Amounts, dates and requirement IDs are unchanged.

---

# STAGE S2: Delivery to Node + test data (phases 13, 14)

The Node plan already specifies this stage in full.

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R2.1 | Approved Python test cases can be pulled into Node's current plan with their identity (`external_key` = Python case id) | Pulling twice inserts once, then updates; retired cases are disabled |
| R2.2 | Python data needs become draft `test_data_sets` | A `kind=real` need appears as a draft set for a person to fill and approve |
| R2.3 | Fake values differ per run | Two runs of one case use different fake emails |
| R2.4 | Python cases flagged `needs_re_review` are **held** in Node: disabled, `disabledReason="source_changed"` | A held case is not run |
| R2.5 | The chain (requirements → UC → AC → TC) exports as XLSX/DOCX | One file holds all four sheets |

## Code implementation

- [ ] **Node plan Tasks 1.1–1.4** (quality endpoint allowlist, `pythonClient.ts`, chain export, hand-over).
- [ ] **Node plan Task 2.0**: Python decision **0078** (delivery un-parked). **Gate.**
- [ ] **Node plan Tasks 2.1–2.7** (external identity columns, migration 0081, `planDelivery`, fake seed, `deliveryApply`, `TcRun` events, pull route + "Send to Test Plan" button).
- [ ] **Extra check for R2.4.**
  - Make sure the `hold` branch of `planDelivery` (Node plan Task 2.2) sets
    `enabled=false, disabledReason="source_changed"`.
  - Add this case to that task's test table:

```ts
// in planDelivery.test.ts (Node plan Task 2.2)
it("holds a delivered case whose Python source needs re-review", () => {
  const plan = planDelivery(
    [{ externalKey: "py-1", updatedAt: "2026-12-01T00:00:00Z", needsReReview: true } as never],
    [{ id: 7, externalKey: "py-1", externalUpdatedAt: new Date("2026-11-01") } as never],
  );
  expect(plan).toContainEqual(expect.objectContaining({ action: "hold", caseId: 7 }));
});
```

  - **Verified 2026-12-11:** the Python delivery endpoint (`GET /tc-sets/{set_id}/delivery`,
    `api.py:284`) **leaves out** an approved case that needs re-review:
    - `ready` = `status == "approved" and not needs_re_review`;
    - `retired` = previously pulled cases whose `status != "approved"`.

    So there is **no flag**. Node must treat "pulled before, now in neither `cases` nor
    `retired`" as `hold`. Replace the `needsReReview: true` input in the test above with
    "absent from the payload", and record this in decision 0078.

**Testers check (S2):** the Node plan's Stage 1 and Stage 2 hand-over lists, plus R2.4.

---

# STAGE S3: Test Lab with approved run plans (phase 15)

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R3.1 | Folders (suites), schedules (once/daily/weekly), reminders and Teams messages | Node plan Stage 3 hand-over list |
| R3.2 | A schedule names its **environment** and needs an **approval** before it runs (N2) | An unapproved schedule is skipped and logged `schedule.not_approved` |
| R3.3 | Editing a schedule's folder, environment, rule or case list clears its approval | After an edit, the schedule shows "needs approval" |
| R3.4 | Only users with `execute` approve, and the approver is recorded | Approve → `approvedByUserId`, `approvedAt` set |

## Code implementation

- [ ] **Node plan Tasks 3.1–3.7.**

### Task 3.8: Run-plan approval, pure part

**Files:**
- Create: `artifacts/api-server/src/lib/schedules/runPlan.ts`
- Test: `artifacts/api-server/src/lib/schedules/runPlan.test.ts`

**Interfaces:**
- Produces:
  - `scheduleConfigHash(s: ScheduleShape): string`
  - `scheduleIsRunnable(s: ApprovalShape, currentHash: string): RunnableVerdict`

- [ ] **Step 1: Write the failing test**

```ts
// runPlan.test.ts
import { describe, expect, it } from "vitest";
import { scheduleConfigHash, scheduleIsRunnable } from "./runPlan";

const base = { folderId: 3, environmentLabel: "UAT", rule: "daily", caseIds: [5, 2] };

describe("scheduleConfigHash", () => {
  it("ignores case order", () => {
    expect(scheduleConfigHash(base)).toBe(scheduleConfigHash({ ...base, caseIds: [2, 5] }));
  });
  it("changes with environment", () => {
    expect(scheduleConfigHash(base)).not.toBe(scheduleConfigHash({ ...base, environmentLabel: "SIT" }));
  });
});

describe("scheduleIsRunnable", () => {
  const h = scheduleConfigHash(base);
  it("refuses a disabled schedule", () => {
    expect(scheduleIsRunnable({ enabled: false, approvedAt: new Date(), approvedConfigHash: h }, h))
      .toEqual({ ok: false, reason: "disabled" });
  });
  it("refuses when never approved", () => {
    expect(scheduleIsRunnable({ enabled: true, approvedAt: null, approvedConfigHash: null }, h))
      .toEqual({ ok: false, reason: "not_approved" });
  });
  it("refuses when changed since approval", () => {
    expect(scheduleIsRunnable({ enabled: true, approvedAt: new Date(), approvedConfigHash: "old" }, h))
      .toEqual({ ok: false, reason: "changed_since_approval" });
  });
  it("runs when approved and unchanged", () => {
    expect(scheduleIsRunnable({ enabled: true, approvedAt: new Date(), approvedConfigHash: h }, h))
      .toEqual({ ok: true });
  });
});
```

- [ ] **Step 2: Run it and expect it to fail.**
  `pnpm --filter @workspace/api-server exec vitest run src/lib/schedules/runPlan.test.ts`
  should fail because `./runPlan` cannot be resolved.

- [ ] **Step 3: Write the implementation**

```ts
// runPlan.ts
import { createHash } from "node:crypto";

export interface ScheduleShape {
  folderId: number;
  environmentLabel: string;
  rule: string;
  caseIds: number[];
}
export interface ApprovalShape {
  enabled: boolean;
  approvedAt: Date | null;
  approvedConfigHash: string | null;
}
export type RunnableVerdict =
  | { ok: true }
  | { ok: false; reason: "disabled" | "not_approved" | "changed_since_approval" };

export function scheduleConfigHash(s: ScheduleShape): string {
  const canonical = JSON.stringify({
    f: s.folderId,
    e: s.environmentLabel.trim(),
    r: s.rule,
    c: [...s.caseIds].sort((a, b) => a - b),
  });
  return createHash("sha256").update(canonical).digest("hex");
}

export function scheduleIsRunnable(s: ApprovalShape, currentHash: string): RunnableVerdict {
  if (!s.enabled) return { ok: false, reason: "disabled" };
  if (!s.approvedAt || !s.approvedConfigHash) return { ok: false, reason: "not_approved" };
  if (s.approvedConfigHash !== currentHash) return { ok: false, reason: "changed_since_approval" };
  return { ok: true };
}
```

- [ ] **Step 4: Run it and expect it to pass** (same command as Step 2).

### Task 3.9: Run-plan approval, wiring

**Files:**
- Modify:
  - `lib/db/src/schema/testLab.ts` (from Node plan Task 3.1)
  - `artifacts/api-server/src/lib/schedules/scheduler.ts` (Node plan Task 3.3)
  - `artifacts/api-server/src/routes/testLab.ts` (Node plan Task 3.5)
  - `lib/api-spec/openapi.yaml`, `lib/auth/policy.ts`
  - `artifacts/testpilot/src/pages/test-lab.tsx`
- Create: `lib/db/drizzle/0085_schedule_run_plan_approval.sql`

- [ ] **Step 1: Add the columns to `testSchedulesTable`.**

```ts
environmentLabel: text("environment_label").notNull().default("default"),
approvedByUserId: integer("approved_by_user_id"),
approvedAt: timestamp("approved_at", { withTimezone: true }),
approvedConfigHash: text("approved_config_hash"),
```

  The migration:

```sql
ALTER TABLE test_schedules ADD COLUMN IF NOT EXISTS environment_label text NOT NULL DEFAULT 'default';
ALTER TABLE test_schedules ADD COLUMN IF NOT EXISTS approved_by_user_id integer;
ALTER TABLE test_schedules ADD COLUMN IF NOT EXISTS approved_at timestamptz;
ALTER TABLE test_schedules ADD COLUMN IF NOT EXISTS approved_config_hash text;
```

- [ ] **Step 2: Gate the scheduler tick.**
  - In the claimed-schedule loop, before `startPlanRun()`, compute
    `scheduleConfigHash({ folderId, environmentLabel, rule, caseIds })`, with `caseIds` read
    from `test_folder_cases`.
  - If `scheduleIsRunnable(...)` is not ok:
    - log `schedule.not_approved` with the reason;
    - advance `nextRunAt` with `nextRun()` (so it does not spin);
    - do **not** start a run.
- [ ] **Step 3: Add the approval route.**
  - `POST /projects/:id/test-lab/schedules/:scheduleId/approve`, with capability `execute`.
  - It sets `approvedByUserId = req.user.id`, `approvedAt = now`,
    `approvedConfigHash = current hash`.
  - The `PATCH` schedule route sets all three back to `null` whenever folder, environment,
    rule or cases change.
  - Tests follow the `routes/defects.test.ts` pattern: `vi.hoisted` `mockDb`, with
    `handlerFor(path, method)`.
- [ ] **Step 4: Update the UI.** Each schedule row shows "Approved by X on D" or a
  **Needs approval** button.
- [ ] **Step 5:** Run `pnpm run typecheck` and both test suites.
- [ ] **Step 6: Checkpoint.**

**Testers check (S3):**
- The Node plan Stage 3 list.
- An unapproved schedule never runs.
- Approve it, and it runs at the next tick.
- Change the environment, and it stops until it is approved again.

---

# STAGE S4: Safe healing + draft defects (phases 16, 17)

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R4.1 | In `propose` mode, a heal never changes `test_cases.script_content`; it creates a **heal proposal** with a before/after diff | After a healed run, `script_content` is byte-identical and one pending proposal exists |
| R4.2 | Accepting applies the proposal only if the case has not changed since (hash check) | If the case was edited in between, accept answers 409 `case_changed` |
| R4.3 | Rejecting keeps the test as it is | The proposal status is `rejected` and the script is unchanged |
| R4.4 | Heal mode per project (N3); default `propose` for `brd_v2`, `auto` otherwise | Existing projects behave exactly as today |
| R4.5 | The heal-memory lookup matches what it stores (K6) | The second identical heal increments `timesReused` |
| R4.6 | Run-created defects are drafts; confirm → `open`, dismiss → `dismissed` (N1) | A failed case makes a draft; Jira push ignores drafts |
| R4.7 | Flaky cases are flagged: at least 2 flips in the last 5 results | Pass/fail/pass/fail marks the draft `flaky=true` |

## Code implementation

### Task 4.1: Fix the heal-memory mismatch (K6)

**Files:**
- Modify: `artifacts/api-server/src/lib/agents/orchestrator.ts:6423-6430`
- Create: `artifacts/api-server/src/lib/healing/memoryKey.ts`
- Test: `artifacts/api-server/src/lib/healing/memoryKey.test.ts`

- [ ] **Step 1: Write the failing test.**

```ts
import { expect, it } from "vitest";
import { healMemoryKey } from "./memoryKey";

it("is the same string for lookup and insert", () => {
  expect(healMemoryKey("#submit")).toBe("Selector drift: #submit");
});
```

- [ ] **Step 2:** Run it and expect it to fail, because the module does not exist.
- [ ] **Step 3: Implement it.**

```ts
export const healMemoryKey = (failedSelector: string): string => `Selector drift: ${failedSelector}`;
```

- [ ] **Step 4: Use it in the orchestrator.**
  - Replace the `errorContext` value in **both** the select at `:6424` and the insert at
    `:6428` with `healMemoryKey(cr.failedSelector)`.
  - Existing rows already use the `"Selector drift: …"` form, so no data migration is needed.
- [ ] **Step 5:** Run the test and expect it to pass. Then run
  `pnpm --filter @workspace/api-server run test -- orchestrator` to check that no
  orchestrator test broke.

### Task 4.2: Heal proposals, pure part

**Files:**
- Create: `artifacts/api-server/src/lib/healing/proposals.ts`
- Test: `artifacts/api-server/src/lib/healing/proposals.test.ts`

**Interfaces:**
- Produces:
  - `type HealMode = "auto" | "propose"`
  - `healModeFor(source: string, testConfig: { healMode?: HealMode } | null | undefined): HealMode`
  - `scriptHash(script: string): string`
  - `healDiff(oldSteps: unknown[], newSteps: unknown[]): HealDiffLine[]`
  - `applyHealProposal(currentScript: string, p: { baseScriptHash: string; proposedScript: string }): ApplyResult`

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from "vitest";
import { applyHealProposal, healDiff, healModeFor, scriptHash } from "./proposals";

describe("healModeFor", () => {
  it("defaults brd_v2 cases to propose", () => expect(healModeFor("brd_v2", null)).toBe("propose"));
  it("keeps other cases on auto", () => expect(healModeFor("llm", {})).toBe("auto"));
  it("project setting wins", () => expect(healModeFor("llm", { healMode: "propose" })).toBe("propose"));
});

describe("healDiff", () => {
  it("lists only changed steps", () => {
    const before = [{ action: "click", selector: "#a" }, { action: "fill", selector: "#b" }];
    const after = [{ action: "click", selector: "#a2" }, { action: "fill", selector: "#b" }];
    expect(healDiff(before, after)).toEqual([
      { index: 0, before: JSON.stringify(before[0]), after: JSON.stringify(after[0]) },
    ]);
  });
  it("reports added steps", () => {
    expect(healDiff([], [{ a: 1 }])).toEqual([{ index: 0, before: null, after: '{"a":1}' }]);
  });
});

describe("applyHealProposal", () => {
  const current = '{"uiSteps":[]}';
  it("applies when the case is unchanged", () => {
    expect(applyHealProposal(current, { baseScriptHash: scriptHash(current), proposedScript: "NEW" }))
      .toEqual({ ok: true, script: "NEW" });
  });
  it("refuses when the case changed", () => {
    expect(applyHealProposal(current, { baseScriptHash: "stale", proposedScript: "NEW" }))
      .toEqual({ ok: false, reason: "case_changed" });
  });
});
```

- [ ] **Step 2:** Run it and expect it to fail, because the module does not exist.
- [ ] **Step 3: Write the implementation**

```ts
import { createHash } from "node:crypto";

export type HealMode = "auto" | "propose";
export interface HealDiffLine { index: number; before: string | null; after: string | null }
export type ApplyResult = { ok: true; script: string } | { ok: false; reason: "case_changed" };

export function healModeFor(
  source: string,
  testConfig: { healMode?: HealMode } | null | undefined,
): HealMode {
  if (testConfig?.healMode === "auto" || testConfig?.healMode === "propose") return testConfig.healMode;
  return source === "brd_v2" ? "propose" : "auto";
}

export const scriptHash = (script: string): string =>
  createHash("sha256").update(script).digest("hex");

export function healDiff(oldSteps: unknown[], newSteps: unknown[]): HealDiffLine[] {
  const out: HealDiffLine[] = [];
  const n = Math.max(oldSteps.length, newSteps.length);
  for (let i = 0; i < n; i++) {
    const a = i < oldSteps.length ? JSON.stringify(oldSteps[i]) : null;
    const b = i < newSteps.length ? JSON.stringify(newSteps[i]) : null;
    if (a !== b) out.push({ index: i, before: a, after: b });
  }
  return out;
}

export function applyHealProposal(
  currentScript: string,
  p: { baseScriptHash: string; proposedScript: string },
): ApplyResult {
  if (scriptHash(currentScript) !== p.baseScriptHash) return { ok: false, reason: "case_changed" };
  return { ok: true, script: p.proposedScript };
}
```

- [ ] **Step 4:** Run it and expect it to pass.

### Task 4.3: Heal proposals table, orchestrator hook, routes

**Files:**
- Create:
  - `lib/db/src/schema/healProposals.ts` (export it from `lib/db/src/schema/index.ts`)
  - `lib/db/drizzle/0086_heal_proposals.sql`
  - `artifacts/api-server/src/routes/healProposals.ts`, mounted in `routes/index.ts`
- Modify:
  - `artifacts/api-server/src/lib/agents/orchestrator.ts:6440-6452` and `:6479-6481`
  - `openapi.yaml`, `policy.ts`
  - the frontend case page or a new `components/heal-proposals.tsx`

- [ ] **Step 1: Schema** (match the index style used in `projects.ts`)

```ts
export const healProposalsTable = pgTable("heal_proposals", {
  id: serial("id").primaryKey(),
  projectId: integer("project_id").notNull(),
  caseId: integer("case_id").notNull().references(() => testCasesTable.id, { onDelete: "cascade" }),
  runId: integer("run_id"),
  kind: text("kind").notNull(), // "selector_heal" | "interpreted_steps"
  baseScriptHash: text("base_script_hash").notNull(),
  proposedScript: text("proposed_script").notNull(),
  diff: jsonb("diff").$type<HealDiffLine[]>().notNull(),
  status: text("status").notNull().default("pending"), // pending | accepted | rejected
  decidedByUserId: integer("decided_by_user_id"),
  decidedAt: timestamp("decided_at", { withTimezone: true }),
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
}, (t) => [index("heal_proposals_case_status_idx").on(t.caseId, t.status)]);
```

  Write the same table as SQL in `0086_heal_proposals.sql`. Use `CREATE TABLE IF NOT EXISTS`
  and `CREATE INDEX IF NOT EXISTS`.
- [ ] **Step 2: Hook the orchestrator.**
  - At `:6446-6452`, before the `db.update(testCasesTable)`, read `tc.source` and the
    project's `testConfig`. Use the variables already in scope at that point; open the
    function and use their real names.
  - In `propose` mode:

```ts
if (healModeFor(caseRow.source, projectTestConfig) === "propose") {
  const proposed = JSON.stringify({ ...parsed, uiSteps: healedSteps });
  await bestEffort(() => db.insert(healProposalsTable).values({
    projectId, caseId: caseRow.id, runId, kind: "selector_heal",
    baseScriptHash: scriptHash(caseRow.scriptContent ?? ""),
    proposedScript: proposed,
    diff: healDiff(parsed.uiSteps ?? [], healedSteps),
  }), "heal proposal insert");
} else {
  /* existing db.update(testCasesTable)... unchanged */
}
```

  - Apply the same branch at `:6479-6481` with `kind: "interpreted_steps"` and
    `cr.interpretedUiSteps`.
  - The `promote` fields (`:6446`: `verification`, `enabled`) still apply in both modes.
    They are not a change to the steps.
- [ ] **Step 3: Routes** (capability `edit_cases`):
  - `GET /projects/:id/heal-proposals?status=pending`
  - `POST /projects/:id/heal-proposals/:pid/accept`:
    - load the case, then call `applyHealProposal(case.scriptContent ?? "", proposal)`;
    - if ok, update `scriptContent` and mark the proposal `accepted`;
    - otherwise answer 409 `{ error: "case_changed" }`.
  - `POST /projects/:id/heal-proposals/:pid/reject`
  - Write tests for all three with the `defects.test.ts` mock pattern, including the 409 path.
- [ ] **Step 4: UI.**
  - A "Proposed fixes (N)" panel on the test case and on the run report.
  - Each proposal shows its before/after lines from `diff`, with **Accept** and **Reject**.
- [ ] **Step 5:** Run `pnpm run typecheck`, then both test suites.

### Task 4.4: Draft defects and flaky flag

**Files:**
- Create:
  - `artifacts/api-server/src/lib/defects/flaky.ts`
  - `artifacts/api-server/src/lib/defects/flaky.test.ts`
- Modify:
  - Node plan Task 4.1 `lib/defects/fileDefect.ts` (`decideDefectAction`)
  - `routes/defects.ts` PATCH (`:196`): allowed statuses
  - `lib/jira/exportDefects.ts` (`buildDefectExportPlan`, `:290`)
  - `lib/db/src/schema/defects.ts`
- Create: `0087_defect_flaky.sql`

- [ ] **Step 1: Write the failing test**

```ts
import { expect, it } from "vitest";
import { flakiness } from "./flaky";

it("stable failures are not flaky", () =>
  expect(flakiness(["failed", "failed", "failed"])).toEqual({ flaky: false, flips: 0 }));
it("two flips in the window is flaky", () =>
  expect(flakiness(["passed", "failed", "passed"])).toEqual({ flaky: true, flips: 2 }));
it("only the last 5 count", () =>
  expect(flakiness(["passed", "failed", "failed", "failed", "failed", "failed", "failed"]))
    .toEqual({ flaky: false, flips: 0 }));
it("skipped results are ignored", () =>
  expect(flakiness(["passed", "skipped", "passed"])).toEqual({ flaky: false, flips: 0 }));
```

- [ ] **Step 2:** Run it and expect it to fail, because the module does not exist.
- [ ] **Step 3: Implement it.** Outcomes are oldest first.

```ts
export type Outcome = "passed" | "failed" | "skipped" | "blocked" | "auto_healed";

export function flakiness(outcomes: Outcome[], window = 5): { flaky: boolean; flips: number } {
  const decided = outcomes
    .map((o) => (o === "auto_healed" ? "passed" : o))
    .filter((o): o is "passed" | "failed" => o === "passed" || o === "failed")
    .slice(-window);
  let flips = 0;
  for (let i = 1; i < decided.length; i++) if (decided[i] !== decided[i - 1]) flips++;
  return { flaky: flips >= 2, flips };
}
```

- [ ] **Step 4: Make defects drafts (N1).**
  - In `decideDefectAction` (Node plan Task 4.1), a **new** defect gets `status: "draft"`.
  - A reopened defect stays `open`. A person confirmed it before, so it is a known problem.
  - Add a test for each case.
  - Add `flaky: boolean("flaky").notNull().default(false)` to `defectsTable`, plus a
    migration.
  - `autoDefects.ts` (Node plan Task 4.2) reads the last 5 `test_results` statuses for the
    case and sets `flaky`.
- [ ] **Step 5: Status rules.**
  - PATCH accepts `draft → open | dismissed`.
  - `buildDefectExportPlan` skips `draft` and `dismissed`.
  - Add a test that a draft is not pushed.
  - Update the docstring at `defects.ts:15-18` to describe drafts.
- [ ] **Step 6: UI.** On the Defects page:
  - a "Drafts" filter;
  - **Confirm** and **Dismiss** buttons;
  - a "Flaky" badge.
- [ ] **Step 7:** Run `pnpm run typecheck` and the tests.
- [ ] **Step 8: Checkpoint.**

**Testers check (S4):**
- Break a selector on a `brd_v2` case and run it: the run shows `auto_healed`, the stored
  steps are unchanged, and a proposal appears.
- Accept it, and the steps change. Edit the case, then accept an older proposal: you get
  "case changed".
- A failing case creates a **draft** defect, and Jira push skips it until it is confirmed.
- A case that alternates pass and fail is flagged flaky.

---

# STAGE S5: Quality findings + customer questions (phase 9)

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R5.1 | Every requirement has a **findings list** built from existing data: failed `testable`/`atomic`/`business_language` verdicts, open questions and set-check failures | API returns findings, each with kind, severity, message and source |
| R5.2 | Quality score 0–100 per requirement, **separate** from the confidence score (N5) | An untestable but faithful requirement: quality < 100, confidence = 100 |
| R5.3 | Question pack: all open questions with requirement ref, document ID, quote, question, missing info, blocking | JSON from Python; XLSX from Node |
| R5.4 | Answers import: the filled XLSX is uploaded, and each answer is stored with who answered and when | Answer stored, requirement `needs_re_review=true`, answer shown as proof `customer_answer` |
| R5.5 | A requirement with an unanswered **blocking** question cannot be approved | Approve → 409 `blocking_question_open` |

## Code implementation

### Task 5.1: Decision record 0081 (gate)

- [ ] Write `docs/decisions/0081-quality-findings-and-question-pack.md`:
  - the mapping from verdicts to quality and confidence (N5);
  - the severities;
  - the stable question key (`sha256(requirement_id + question text)[:16]`);
  - the answers table;
  - the approval gate;
  - **no** new word list (decision 0013).

  Get approval.

### Task 5.2: Pure findings and score

**Files:**
- Create: `python/ai-service/src/ai_service/modules/requirements/quality.py`
- Test: `python/ai-service/tests/test_requirement_quality.py`

**Interfaces:**
- Consumes the verdict names from `check.py:15` (`VERDICT_NAMES`) and the question item shape
  `{question, missing_info, blocking}` (`prompts.py:108`).
- Produces:
  - `findings_for(q: QualityIn) -> list[Finding]`
  - `quality_score(fs: list[Finding]) -> int`
  - `confidence_score(verdicts: dict[str, bool]) -> int`
  - `question_key(requirement_id: uuid.UUID, question: str) -> str`

- [ ] **Step 1: Write the failing test**

```python
import uuid

from ai_service.modules.requirements.quality import (
    QualityIn, confidence_score, findings_for, quality_score, question_key,
)

RID = uuid.UUID("01900000-0000-7000-8000-000000000001")


def q(**kw):  # type: ignore[no-untyped-def]
    base = dict(requirement_id=RID, verdicts={}, open_questions=[], answered_keys=set(),
                set_failures=[])
    base.update(kw)
    return QualityIn(**base)


def test_clean_requirement_has_no_findings() -> None:
    assert findings_for(q(verdicts={"testable": True, "atomic": True})) == []
    assert quality_score([]) == 100


def test_untestable_is_major_quality_finding() -> None:
    fs = findings_for(q(verdicts={"testable": False}))
    assert [(f.kind, f.severity) for f in fs] == [("untestable", "major")]
    assert quality_score(fs) == 80


def test_unfaithful_affects_confidence_not_quality() -> None:
    v = {"faithful": False, "testable": True}
    assert findings_for(q(verdicts=v)) == []
    assert confidence_score(v) < 100


def test_blocking_question_is_blocking_until_answered() -> None:
    oq = [{"question": "Which policy?", "missing_info": "limit value", "blocking": True}]
    fs = findings_for(q(open_questions=oq))
    assert [(f.kind, f.severity) for f in fs] == [("open_question", "blocking")]
    key = question_key(RID, "Which policy?")
    assert findings_for(q(open_questions=oq, answered_keys={key})) == []


def test_score_floor_is_zero() -> None:
    oq = [{"question": f"q{i}", "missing_info": "", "blocking": True} for i in range(3)]
    assert quality_score(findings_for(q(open_questions=oq))) == 0


def test_question_key_is_stable() -> None:
    assert question_key(RID, "Which policy?") == question_key(RID, "Which policy?")
    assert len(question_key(RID, "x")) == 16
```

- [ ] **Step 2:** `uv run pytest tests/test_requirement_quality.py -v` should fail with `ModuleNotFoundError`.
- [ ] **Step 3: Write the implementation**

```python
# src/ai_service/modules/requirements/quality.py
"""Quality findings and scores for requirements (decision 0081).

Quality = is the requirement itself clear and testable.
Confidence = did we extract it correctly. Kept apart on purpose (N5).
Built only from data the module already produces; no word lists (decision 0013).
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

Severity = Literal["blocking", "major", "minor"]

QUALITY_VERDICTS: dict[str, tuple[str, Severity]] = {
    "testable": ("untestable", "major"),
    "atomic": ("not_atomic", "minor"),
    "business_language": ("technical_wording", "minor"),
}
CONFIDENCE_VERDICTS: tuple[str, ...] = ("faithful", "obligation_kept", "sub_items_complete")
PENALTY: dict[Severity, int] = {"blocking": 50, "major": 20, "minor": 5}


@dataclass(frozen=True)
class Finding:
    kind: str
    severity: Severity
    message: str
    source: str


@dataclass(frozen=True)
class QualityIn:
    requirement_id: uuid.UUID
    verdicts: dict[str, bool]
    open_questions: list[dict[str, Any]]
    answered_keys: set[str] = field(default_factory=set)
    set_failures: list[str] = field(default_factory=list)


def question_key(requirement_id: uuid.UUID, question: str) -> str:
    return hashlib.sha256(f"{requirement_id}\x00{question.strip()}".encode()).hexdigest()[:16]


def findings_for(q: QualityIn) -> list[Finding]:
    out: list[Finding] = []
    for verdict, (kind, severity) in QUALITY_VERDICTS.items():
        if q.verdicts.get(verdict) is False:
            out.append(Finding(kind, severity, f"Independent check: not {verdict}", "check"))
    for item in q.open_questions:
        text = str(item.get("question", "")).strip()
        if not text or question_key(q.requirement_id, text) in q.answered_keys:
            continue
        severity: Severity = "blocking" if item.get("blocking") else "major"
        out.append(Finding("open_question", severity, text, "open_question"))
    for failure in q.set_failures:
        out.append(Finding("set_check", "minor", failure, "set_check"))
    return out


def quality_score(findings: list[Finding]) -> int:
    return max(0, 100 - sum(PENALTY[f.severity] for f in findings))


def confidence_score(verdicts: dict[str, bool]) -> int:
    checked = [v for v in CONFIDENCE_VERDICTS if v in verdicts]
    if not checked:
        return 100
    passed = sum(1 for v in checked if verdicts[v])
    return round(100 * passed / len(checked))
```

- [ ] **Step 4:** Run the tests, ruff and mypy, and expect them to pass.

### Task 5.3: Answers table, read API, question pack, approval gate

**Files:**
- Modify:
  - `modules/requirements/models.py`, adding the `RequirementAnswer` model:

    | column | type |
    |---|---|
    | `id`, `tenant_id`, `project_id` | as usual |
    | `requirement_id` | `_fk("requirements.id")` |
    | `question_key` | text |
    | `question` | text |
    | `answer` | text |
    | `answered_by` | text |
    | `answered_on` | date |
    | `source` | text, check `customer_pack` or `reviewer` |
    | `created_at` | timestamp |

    Add a unique constraint on (`requirement_id`, `question_key`).
  - `modules/requirements/review_api.py`, adding the routes below
  - `modules/requirements/review.py`, adding the approve gate
- Create: `migrations/versions/0049_requirement_answers.py` (`revision="0049"`, `down_revision="0048"`)
- Test: `tests/test_requirement_quality_api.py`, using the `client` fixture and the
  existing requirement seed helpers in `tests/requirements_helpers.py`

**New routes** (on the requirements `router`, with full paths and `ContextDep`/`SessionDep`):

1. `GET /requirement-sets/{set_id}/quality`: per requirement `{ref, quality_score,
   confidence_score, findings[]}`. Verdicts come from `requirement_checks` rows where
   `check_kind == "independent"`, as `{check_name: passed}`.
   - **Verified 2026-12-11:** `@router.get("/requirement-sets/{set_id}/quality")` already
     exists at `review_api.py:710`, and export uses `export_check.quality_summary`.
     **Extend that route**: add a `per_requirement` list holding the fields above, and keep
     its current response keys unchanged, because Node plan Task 1.1 allowlists it as it
     is. Do not create a second route.
2. `GET /requirement-sets/{set_id}/question-pack`: rows `{question_key, requirement_ref,
   doc_id, section, quote, question, missing_info, blocking}`, unanswered only.
3. `POST /requirement-sets/{set_id}/question-answers`: body
   `{answers: [{question_key, answer, answered_by, answered_on}]}`.
   - Unknown keys → 422 listing them.
   - For each answer: insert a `RequirementAnswer`, set the requirement's
     `needs_re_review = True`, and record a review row (action `"answered"`) using the
     existing review history writer.
4. In the approve path of `review.py`: compute `findings_for(...)`. If any finding has
   `severity == "blocking"`, raise `ConflictError("blocking_question_open", ...)`.
   Waivers come in S9.

- [ ] **Step 1:** Write API tests for each route:
  - quality returns both scores;
  - the pack excludes answered questions;
  - answers with an unknown key give 422;
  - approve is blocked, then allowed after the answer.
- [ ] **Step 2:** Run them and expect them to fail.
- [ ] **Step 3:** Implement the model, the migration, the routes and the gate.
- [ ] **Step 4:** Run `uv run pytest -q; uv run ruff check; uv run mypy`, plus a live
  migration test: `uv run pytest -m live tests/live -k migration` if one exists for upgrades.
- [ ] **Step 5:** Re-run the S0 scorecard. It must show no regression.

### Task 5.4: Node: allowlist, XLSX pack, upload, UI

**Files:**
- Modify:
  - `artifacts/api-server/src/routes/brdV2.ts` `ALLOWED` (`:33-175`)
  - `artifacts/api-server/src/routes/brdV2Native.ts` (Node plan Task 1.3)
  - `artifacts/testpilot/src/components/brd-v2/v2-requirements-tab.tsx`, `v2-api.ts`
- Test: `brdV2.test.ts`, `brdV2Native.test.ts`

- [ ] **Step 1: Allowlist rules:**

```ts
{ method: "GET",  path: new RegExp(`^/requirement-sets/(${UUID})/quality$`),           to: "/requirement-sets/$1/quality" },
{ method: "GET",  path: new RegExp(`^/requirement-sets/(${UUID})/question-pack$`),     to: "/requirement-sets/$1/question-pack" },
{ method: "POST", path: new RegExp(`^/requirement-sets/(${UUID})/question-answers$`),  to: "/requirement-sets/$1/question-answers" },
```

  (Skip any rule that Node plan Task 1.1 already added.) Add a `pythonPath` test for each.
- [ ] **Step 2: Native routes.**
  - `GET /v2/projects/:id/requirement-sets/:setId/question-pack.xlsx`:
    - fetch the JSON with `callPython` (Node plan Task 1.2);
    - build a sheet with `buildWorkbook` (`lib/exporters/xlsx/sheet.ts:166`);
    - columns: Key (hidden is fine), Requirement, Document ID, Section, Quote, Question,
      Missing info, Blocking, **Answer**, **Answered by**, **Answered on**.
  - `POST /v2/projects/:id/requirement-sets/:setId/question-answers.xlsx`:
    - parse the uploaded sheet with the existing XLSX reader used by the test-data
      `excel` source (find it next to the `test_data_sets` import code);
    - keep only rows with a non-empty Answer;
    - forward them as JSON.
- [ ] **Step 3: UI.** On the Requirements tab:
  - quality and confidence chips on each item;
  - findings listed under the item;
  - a toolbar with **Download questions** and **Upload answers**;
  - an answer shown under its question as "Customer answer (name, date)".
- [ ] **Step 4:** Run typecheck and tests.
- [ ] **Step 5: Checkpoint.**

**Testers check (S5):**
- A BRD with "should be fast" and "as per policy" shows findings and a lower quality score.
- Download questions → fill in two answers → upload. Both requirements show the answers and
  "needs re-review".
- A blocking requirement cannot be approved until it is answered.

---

# STAGE S6: Test ideas + Gherkin + bindings (phases 12, 13)

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R6.1 | With `tc_idea_selection=True`, a test-case run stops after variants with status `awaiting_selection` and shows the ideas | The run shows ideas; no cases are written yet |
| R6.2 | Pre-selection: `main` is always selected; others are selected in order up to `tc_ideas_per_criterion`; the rest are `proposed` | 1 criterion with 6 variants and cap 3 → 3 selected, 3 proposed |
| R6.3 | A person selects or declines ideas (bulk too), then **Continue** writes cases only for selected ideas | Declined ideas have no case and show as "not covered by choice" in coverage |
| R6.4 | `.feature` export per use case, made by code from stored cases (not by the AI), with tags `@UC3 @AC2 @TC1 @req-<ref>` | The file opens in any Gherkin viewer |
| R6.5 | Every exported feature passes the structural checker; a failing feature is not exported | A checker error → 422 with line numbers |
| R6.6 | Node computes a binding per step: `bound`, `needs_data` or `unbound` (N7) | A manual-only step shows `unbound` |
| R6.7 | A case with any `unbound` step is never run automatically; its result is `blocked` with reason `unbound_step`, **never passed** | A run with such a case shows it as blocked |

## Code implementation

### Task 6.1: Decision records 0082, 0083 (gate)

- [ ] **0082 test-idea selection:**
  - the two-phase run;
  - new run status `awaiting_selection`;
  - `tc_variants.selection` (`proposed|selected|declined`);
  - settings `tc_idea_selection: bool = False` and `tc_ideas_per_criterion: int = 3`.
- [ ] **0083 Gherkin export:**
  - the mapping: preconditions → `Given`; steps → `When` / `And`; `expected_result` → `Then`;
  - the tags;
  - own structural checker, with no new dependency (K13);
  - language = the document language for step text, with English Gherkin keywords
    (decision 0063).
- [ ] Get approval.

### Task 6.2: Pure pre-selection

**Files:**
- Create: `python/ai-service/src/ai_service/modules/test_cases/ideas.py`
- Test: `python/ai-service/tests/test_tc_ideas.py`

**Interfaces:**
- Consumes `Variant` from `variants.py` (fields `technique`, `key`, `label`, `basis`,
  `dropped`). The key format is `"{technique}:{criterion_id}:{key}"`.
- Produces `preselect(variants: list[IdeaIn], cap: int) -> dict[str, Selection]`, keyed by
  variant key.

- [ ] **Step 1: Write the failing test**

```python
from ai_service.modules.test_cases.ideas import IdeaIn, preselect


def idea(tech: str, crit: str = "c1", n: int = 0) -> IdeaIn:
    return IdeaIn(key=f"{tech}:{crit}:{n}", criterion_id=crit, technique=tech, dropped=False)


def test_main_always_selected_even_over_cap() -> None:
    out = preselect([idea("main"), idea("limit_at")], cap=1)
    assert out == {"main:c1:0": "selected", "limit_at:c1:0": "proposed"}


def test_cap_per_criterion_in_given_order() -> None:
    ideas = [idea("main"), idea("limit_at"), idea("limit_above"), idea("other_actor")]
    out = preselect(ideas, cap=3)
    assert [out[i.key] for i in ideas] == ["selected", "selected", "selected", "proposed"]


def test_caps_are_per_criterion() -> None:
    ideas = [idea("main", "c1"), idea("limit_at", "c1"), idea("main", "c2"), idea("limit_at", "c2")]
    assert set(preselect(ideas, cap=2).values()) == {"selected"}


def test_dropped_variants_are_left_out() -> None:
    ideas = [idea("main"), IdeaIn(key="x:c1:0", criterion_id="c1", technique="x", dropped=True)]
    assert preselect(ideas, cap=3) == {"main:c1:0": "selected"}
```

- [ ] **Step 2:** Run it and expect it to fail, because the module does not exist.
- [ ] **Step 3: Implement it.**

```python
# src/ai_service/modules/test_cases/ideas.py
"""Pre-select test ideas before cases are written (decision 0082)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

Selection = Literal["proposed", "selected", "declined"]


@dataclass(frozen=True)
class IdeaIn:
    key: str
    criterion_id: str
    technique: str
    dropped: bool


def preselect(variants: list[IdeaIn], cap: int) -> dict[str, Selection]:
    out: dict[str, Selection] = {}
    used: dict[str, int] = defaultdict(int)
    for v in variants:
        if v.dropped:
            continue
        if v.technique == "main":
            out[v.key] = "selected"
            used[v.criterion_id] += 1
    for v in variants:
        if v.dropped or v.key in out:
            continue
        if used[v.criterion_id] < cap:
            out[v.key] = "selected"
            used[v.criterion_id] += 1
        else:
            out[v.key] = "proposed"
    return out
```

- [ ] **Step 4:** Run it and expect it to pass.

### Task 6.3: Two-phase test-case run

**Files:**
- Modify:
  - `modules/test_cases/models.py` (`tc_variants`: add `selection` text, server default
    `'selected'` so old rows keep today's behaviour; run status check: add
    `awaiting_selection`)
  - `modules/test_cases/tasks.py`
  - `modules/test_cases/review_api.py`
  - `jobs/celery_app.py` and `jobs/llm_worker.py`
  - `config.py`
- Create: `migrations/versions/0050_tc_idea_selection.py`
- Test: `tests/test_tc_selection.py`, using `FakeTestCaseGemini` (`tests/tc_helpers.py:60`)

- [ ] **Step 1: Write the tests:**
  - with the setting on, a run ends `awaiting_selection` with no `test_cases_v2` rows;
  - `POST /tc-sets/{set_id}/ideas/selection` with
    `{"selected": [...], "declined": [...]}` updates `selection`;
  - `POST /tc-runs/{run_id}/continue` writes cases only for `selected`;
  - coverage lists declined ideas as `not_covered_by_choice`;
  - with the setting off, the run is unchanged.
- [ ] **Step 2:** Run them and expect them to fail.
- [ ] **Step 3: Implement it.**
  - In `run_test_cases` (`tasks.py`), split the existing body at the point after variants
    are stored:
    - phase 1 stores variants with `preselect()` results;
    - if `settings.tc_idea_selection`, set the run to `awaiting_selection` and return.
  - New Celery task `TEST_CASES_CONTINUE_TASK_NAME = "test_cases.continue"`: phase 2 writes
    cases for selected variants.
  - Add `GET /tc-sets/{set_id}/ideas`.
  - Add the new run kind and status to `events.py run_kinds` (with Node plan Task 2.5).
  - Find the existing coverage code (`grep -n "coverage" modules/test_cases/*.py`) and add
    `not_covered_by_choice`.
- [ ] **Step 4:** Run `uv run pytest -q`, ruff and mypy.
- [ ] **Step 5:** Re-run the S0 scorecard.

### Task 6.4: Gherkin renderer and checker (pure)

**Files:**
- Create: `python/ai-service/src/ai_service/modules/test_cases/gherkin.py`
- Test: `python/ai-service/tests/test_tc_gherkin.py`

- [ ] **Step 1: Write the failing test**

```python
from ai_service.modules.test_cases.gherkin import GCase, check_feature, render_feature

CASE = GCase(
    ref="UC3-AC2-TC1", title="Transfer just over the limit",
    tags=("UC3", "AC2", "TC1", "req-FT-012"),
    given=("I am logged in as a customer",),
    when=("I transfer 50001 to a saved beneficiary",),
    then=('I see "Limit exceeded"',),
)


def test_render_shape() -> None:
    text = render_feature("UC3 Transfer to saved beneficiary", [CASE])
    assert text.splitlines() == [
        "Feature: UC3 Transfer to saved beneficiary",
        "",
        "  @UC3 @AC2 @TC1 @req-FT-012",
        "  Scenario: UC3-AC2-TC1 Transfer just over the limit",
        "    Given I am logged in as a customer",
        "    When I transfer 50001 to a saved beneficiary",
        '    Then I see "Limit exceeded"',
    ]
    assert check_feature(text) == []


def test_multi_step_uses_and() -> None:
    c = GCase(ref="R", title="T", tags=(), given=("a", "b"), when=("c",), then=("d", "e"))
    lines = render_feature("F", [c]).splitlines()
    assert "    And b" in lines and "    And e" in lines


def test_newlines_and_spaces_in_tags_are_cleaned() -> None:
    c = GCase(ref="R", title="T\nX", tags=("req FT 1",), given=("a\nb",), when=("c",), then=("d",))
    text = render_feature("F", [c])
    assert "@req_FT_1" in text and "Scenario: R T X" in text and "Given a b" in text
    assert check_feature(text) == []


def test_checker_finds_problems() -> None:
    bad = "Scenario: no feature\n    And starts with and\n"
    errors = check_feature(bad)
    assert any("line 1" in e and "Feature" in e for e in errors)
    assert any("line 2" in e and "And" in e for e in errors)


def test_checker_needs_then() -> None:
    text = "Feature: F\n\n  Scenario: S\n    Given a\n    When b\n"
    assert any("Then" in e for e in check_feature(text))


def test_case_without_when_or_then_is_rejected_at_render() -> None:
    c = GCase(ref="R", title="T", tags=(), given=("a",), when=(), then=())
    assert check_feature(render_feature("F", [c]))
```

- [ ] **Step 2:** Run it and expect it to fail, because the module does not exist.
- [ ] **Step 3: Implement it.**

```python
# src/ai_service/modules/test_cases/gherkin.py
"""Render stored test cases as Gherkin, and check the structure (decision 0083).

Made by code from stored cases, never by the model. Keywords are English; step text keeps
the document language (decision 0063). Own checker: no new dependency.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_STEP_WORDS = ("Given", "When", "Then", "And", "But")


@dataclass(frozen=True)
class GCase:
    ref: str
    title: str
    tags: tuple[str, ...]
    given: tuple[str, ...]
    when: tuple[str, ...]
    then: tuple[str, ...]


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _tag(text: str) -> str:
    return "@" + re.sub(r"\s+", "_", text.strip())


def _block(word: str, steps: tuple[str, ...]) -> list[str]:
    lines: list[str] = []
    for i, step in enumerate(s for s in (_one_line(x) for x in steps) if s):
        lines.append(f"    {word if i == 0 else 'And'} {step}")
    return lines


def render_feature(name: str, cases: list[GCase]) -> str:
    lines = [f"Feature: {_one_line(name)}", ""]
    for c in cases:
        if c.tags:
            lines.append("  " + " ".join(_tag(t) for t in c.tags))
        lines.append(f"  Scenario: {_one_line(c.ref)} {_one_line(c.title)}".rstrip())
        lines += _block("Given", c.given) + _block("When", c.when) + _block("Then", c.then)
        lines.append("")
    return "\n".join(lines)


def check_feature(text: str) -> list[str]:
    errors: list[str] = []
    seen_feature = False
    scenario_line = 0
    steps: list[str] = []

    def close(at: int) -> None:
        if not scenario_line:
            return
        if not steps:
            errors.append(f"line {scenario_line}: scenario has no steps")
        if "When" not in steps:
            errors.append(f"line {scenario_line}: scenario has no When step")
        if "Then" not in steps:
            errors.append(f"line {scenario_line}: scenario has no Then step")

    for no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("@"):
            continue
        if line.startswith("Feature:"):
            seen_feature = True
            continue
        if not seen_feature:
            errors.append(f"line {no}: text before 'Feature:'")
            seen_feature = True
        if line.startswith("Scenario:"):
            close(no)
            scenario_line, steps = no, []
            continue
        word = line.split(" ", 1)[0]
        if word in _STEP_WORDS:
            if not scenario_line:
                errors.append(f"line {no}: step outside a scenario")
                continue
            if len(line.split(" ", 1)) < 2:
                errors.append(f"line {no}: empty step")
            if word in ("And", "But"):
                if not steps:
                    errors.append(f"line {no}: first step cannot be {word}")
                    continue
                word = steps[-1]
            steps.append(word)
            continue
        errors.append(f"line {no}: unexpected text")
    close(0)
    if not seen_feature:
        errors.append("line 1: missing 'Feature:'")
    return errors
```

- [ ] **Step 4:** Run it and expect it to pass. If
  `test_checker_finds_problems` does not report "line 1 … Feature", make sure the
  "text before 'Feature:'" message contains the word `Feature`. It does: keep it.
- [ ] **Step 5: Export route.**
  - `GET /tc-sets/{set_id}/gherkin?use_case_id=…` returns
    `{files: [{name: "UC3.feature", text}]}`.
  - It builds `GCase`s from `test_cases_v2` (ref, title), its `preconditions`, its
    `tc_steps` and its `expected_result`. Only approved cases are included.
  - Any `check_feature` error → `ConflictError("gherkin_invalid", errors)`.
  - Add an API test.
  - On the Node side, add an allowlist rule and a **Download .feature (zip)** button that
    uses `createZip` (`lib/zipWriter.ts:71`) in `brdV2Native.ts`.

### Task 6.5: Node binding status

**Files:**
- Create:
  - `artifacts/api-server/src/lib/brdV2/binding.ts`
  - `artifacts/api-server/src/lib/brdV2/binding.test.ts`
- Modify:
  - `deliveryApply.ts` (Node plan Task 2.4): store bindings
  - `lib/runs/startRun.ts` (Node plan Task 3.2): skip unbound
  - `test_cases` schema: add `bindings` jsonb, plus migration `0088_case_bindings.sql`

**Interfaces:**
- Produces:
  - `bindingFor(step: StepIn, approvedData: ReadonlySet<string>): Binding`
  - `caseBlock(bindings: Binding[]): null | "unbound_step" | "needs_data"`

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from "vitest";
import { bindingFor, caseBlock } from "./binding";

describe("bindingFor", () => {
  const data = new Set(["beneficiary_account"]);
  it("manual-only steps are unbound", () =>
    expect(bindingFor({ text: "Check the SMS on the phone", manualOnly: true, dataRefs: [] }, data)).toBe("unbound"));
  it("missing approved data is needs_data", () =>
    expect(bindingFor({ text: "Pick {{payee}}", manualOnly: false, dataRefs: ["payee"] }, data)).toBe("needs_data"));
  it("runnable step with data is bound", () =>
    expect(bindingFor({ text: "Pick {{beneficiary_account}}", manualOnly: false, dataRefs: ["beneficiary_account"] }, data)).toBe("bound"));
});

describe("caseBlock", () => {
  it("unbound wins", () => expect(caseBlock(["bound", "needs_data", "unbound"])).toBe("unbound_step"));
  it("needs_data next", () => expect(caseBlock(["bound", "needs_data"])).toBe("needs_data"));
  it("all bound runs", () => expect(caseBlock(["bound"])).toBeNull());
});
```

- [ ] **Step 2:** Run it and expect it to fail, because the module does not exist.
- [ ] **Step 3: Implement it.**

```ts
export type Binding = "bound" | "needs_data" | "unbound";
export interface StepIn { text: string; manualOnly: boolean; dataRefs: string[] }

export function bindingFor(step: StepIn, approvedData: ReadonlySet<string>): Binding {
  if (step.manualOnly) return "unbound";
  if (step.dataRefs.some((r) => !approvedData.has(r))) return "needs_data";
  return "bound";
}

export function caseBlock(bindings: Binding[]): null | "unbound_step" | "needs_data" {
  if (bindings.includes("unbound")) return "unbound_step";
  if (bindings.includes("needs_data")) return "needs_data";
  return null;
}
```

- [ ] **Step 4: Wiring.**
  - In `deliveryApply.ts`:
    - `manualOnly` = the Python case's `case_kind === "manual"`, or a step the live runner
      cannot perform;
    - `dataRefs` = the case's `tc_data_needs` names;
    - `approvedData` = names in `test_data_sets` for the case with `status="approved"`.
  - Recompute bindings when a test data set is approved, using the existing approve route.
  - In `startPlanRun`: cases whose `caseBlock(...)` is not null are recorded as results with
    status `blocked` and reason `unbound_step` or `needs_data`. They are **not** executed and
    **never** passed.
  - Show the per-step binding chips on the case page.
  - Test: a run with one unbound case gives `blocked=1, passed=0` for it.
- [ ] **Step 5:** Run typecheck and tests.
- [ ] **Step 6: Checkpoint.**

**Testers check (S6):**
- Switch on idea selection: the run stops with ideas listed and `main` ticked. Untick two,
  then Continue: only the ticked ideas get cases, and coverage shows "not covered by choice".
- Download `.feature`: it opens cleanly and the tags show the chain.
- A manual-only case is `blocked: unbound_step`, never passed.
- A case missing approved data is `blocked: needs_data` until its data set is approved.

---

# STAGE S7: Reports, traceability, gap analysis, change flags (phases 18, 19, 20)

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R7.1 | Reports page, defect report export, live runs on the dashboard | Node plan Stage 5 list |
| R7.2 | BRD-vs-execution gap: not covered / not run / failing / passing per requirement | Node plan Stage 6 list |
| R7.3 | **Trace panel** per requirement: requirement → use cases → criteria → test cases → last result → open defect | One click on FT-012 shows the full chain with links |
| R7.4 | A new BRD version holds exactly the affected Node cases (via R2.4) and the trace panel shows "source changed" | Change one line: only its chain is flagged |

## Code implementation

- [ ] **Node plan Tasks 5.1–5.4 and 6.1–6.2.**

### Task 7.3: Pure trace builder

**Files:**
- Create:
  - `artifacts/api-server/src/lib/brdV2/trace.ts`
  - `artifacts/api-server/src/lib/brdV2/trace.test.ts`

**Interfaces:**
- Produces
  `buildTrace(req: {id: string; ref: string}, chain: ChainIn, nodeCases: NodeCaseIn[], results: Map<number, LastResult>, defects: Map<number, {id: number; status: string}>): TraceOut`.
- Takes Python's chain from the existing exports (Node plan Task 1.3 `exportBundle.ts`),
  filtered to one requirement. Node cases are matched by `externalKey`.

- [ ] **Step 1: Write the failing test**

```ts
import { expect, it } from "vitest";
import { buildTrace } from "./trace";

it("joins python chain with node runs and defects", () => {
  const out = buildTrace(
    { id: "r1", ref: "FT-012" },
    { useCases: [{ id: "u1", ref: "UC3", criteria: [{ id: "a2", ref: "AC2", tests: [{ id: "t1", ref: "UC3-AC2-TC1" }] }] }] },
    [{ id: 41, externalKey: "t1", enabled: true, disabledReason: null }],
    new Map([[41, { status: "failed", runId: 9 }]]),
    new Map([[41, { id: 88, status: "open" }]]),
  );
  expect(out.rows).toEqual([
    { useCase: "UC3", criterion: "AC2", test: "UC3-AC2-TC1", nodeCaseId: 41,
      lastResult: "failed", runId: 9, defectId: 88, defectStatus: "open", sourceChanged: false },
  ]);
});

it("marks held cases as source changed and missing cases as not delivered", () => {
  const out = buildTrace(
    { id: "r1", ref: "FT-012" },
    { useCases: [{ id: "u1", ref: "UC3", criteria: [{ id: "a1", ref: "AC1", tests: [{ id: "t1", ref: "T1" }, { id: "t2", ref: "T2" }] }] }] },
    [{ id: 41, externalKey: "t1", enabled: false, disabledReason: "source_changed" }],
    new Map(), new Map(),
  );
  expect(out.rows.map((r) => [r.test, r.nodeCaseId, r.sourceChanged, r.lastResult])).toEqual([
    ["T1", 41, true, "not_run"],
    ["T2", null, false, "not_delivered"],
  ]);
});
```

- [ ] **Step 2:** Run it and expect it to fail, because the module does not exist.
- [ ] **Step 3: Implement it.**

```ts
export interface ChainIn {
  useCases: { id: string; ref: string;
    criteria: { id: string; ref: string; tests: { id: string; ref: string }[] }[] }[];
}
export interface NodeCaseIn { id: number; externalKey: string | null; enabled: boolean; disabledReason: string | null }
export interface LastResult { status: string; runId: number }
export interface TraceRow {
  useCase: string; criterion: string; test: string; nodeCaseId: number | null;
  lastResult: string; runId: number | null; defectId: number | null;
  defectStatus: string | null; sourceChanged: boolean;
}
export interface TraceOut { requirement: { id: string; ref: string }; rows: TraceRow[] }

export function buildTrace(
  req: { id: string; ref: string },
  chain: ChainIn,
  nodeCases: NodeCaseIn[],
  results: Map<number, LastResult>,
  defects: Map<number, { id: number; status: string }>,
): TraceOut {
  const byKey = new Map(nodeCases.filter((c) => c.externalKey).map((c) => [c.externalKey as string, c]));
  const rows: TraceRow[] = [];
  for (const uc of chain.useCases)
    for (const ac of uc.criteria)
      for (const t of ac.tests) {
        const nc = byKey.get(t.id) ?? null;
        const res = nc ? results.get(nc.id) : undefined;
        const def = nc ? defects.get(nc.id) : undefined;
        rows.push({
          useCase: uc.ref, criterion: ac.ref, test: t.ref,
          nodeCaseId: nc?.id ?? null,
          lastResult: !nc ? "not_delivered" : res ? res.status : "not_run",
          runId: res?.runId ?? null,
          defectId: def?.id ?? null, defectStatus: def?.status ?? null,
          sourceChanged: nc?.disabledReason === "source_changed",
        });
      }
  return { requirement: req, rows };
}
```

- [ ] **Step 4:** Run it and expect it to pass.
- [ ] **Step 5: Route and UI.**
  - Route: `GET /v2/projects/:id/requirements/:reqId/trace` in `brdV2Native.ts`.
    - It loads the chain for one requirement.
    - It loads cases by `externalKey`, the latest `test_results` per case and the defect per
      case.
  - UI: a **Trace** button on each requirement card opens a side panel with the rows. Each
    row links to its case, run and defect.
  - Test the route with the mock-DB pattern.
- [ ] **Step 6: Checkpoint.**

**Testers check (S7):**
- The Node plan Stage 5–6 lists.
- The trace for one requirement shows every test and its last result.
- Upload a new BRD version that changes one requirement: only that requirement's chain
  shows "source changed".

---

# STAGE S8: Document sets, section purpose, types v5 (phases 1, 4, 6, 8)

This is the largest Python change. It runs **after** S0 so its effect can be measured.

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R8.1 | Each document has a **role**: brd, annexure, api_spec, policy, notes, clarification or other. The AI suggests, a person confirms | The role table shows the suggestion and who confirmed it |
| R8.2 | Links between documents: `annex_of`, `supersedes`, `duplicate_of`, `answers`. Suggested, then confirmed | Annex A shows "annex of FT_BRD" |
| R8.3 | Reconcile works **across** confirmed linked documents: a refinement or contradiction between the BRD and the annex appears with proof from both | The limit 50,000 vs 1,00,000 conflict shows two proofs |
| R8.4 | Each section has a **purpose** with a reason; facts carry it; nothing is skipped | A "Future scope" section shows its purpose and its facts are labelled `future_scope` |
| R8.5 | Requirement types v5 (security and NFR subtypes, multi-label) are delivered **as config** | Switching `req_kinds_file` changes the types with no code change |
| R8.6 | Clarification answers from S5 can also come as a document with role `clarification` and link `answers` | Its facts link to the questions they answer |

## Code implementation

The ordering inside this stage is fixed: **section purpose → types v5 → roles and links →
cross-document reconcile.** The first two are small, config-led changes. The last two
change pipeline data.

### Task 8.1: Decision records 0084, 0085 (gate)

- [ ] **0084 document roles and links.**
  - Tables:
    - `document_roles`: `document_id`, `role`, `suggested_by` (gemini|person), `confirmed_by`, `confirmed_at`, `reason`.
    - `document_links`: `from_document_id`, `to_document_id`, `link_type`, `status` (suggested|confirmed|rejected), `reason`.
  - Use separate tables, so `documents` stays unchanged.
  - Which stages read confirmed links: only s05 reconcile and s07 reasoning.
- [ ] **0085 section purpose.**
  - It is a new **claim type** `section_purpose`, added to `vocab/data/claim_types_v1.json`
    with a version bump. That way it reuses `document_profiles` (`DocumentProfileClaim`:
    `claim_type`, `subject_block_id`, `claim_data`) and needs **no new table**.
  - `claim_data = {"purpose": <value from a new vocab list section_purposes_v1.json>, "reason": str}`.
  - Facts inherit the purpose of their section block's nearest heading.
- [ ] Get approval for both.

### Task 8.2: Section purpose (no new table)

**Files:**
- Create: `vocab/data/section_purposes_v1.json`. Values: requirement, business_context,
  rule, data, security, example, future_scope, glossary, boilerplate, reference.
- Modify:
  - `vocab/data/claim_types_v1.json`: add `section_purpose` and bump `version`
  - `modules/document_understanding/stages/s035_global_map/prompts.py`: add the claim to
    the profile instructions and bump `PROFILE_PROMPT_VERSION` to `"profile-v9"`
  - `s035_global_map/profile.py`: verify the claim. `subject_block_id` must be a heading
    block, and `purpose` must be in the vocab, or the claim is `rejected`
  - `s04_extract`: attach `section_purpose` to each fact's labels from its section's claim
  - `modules/requirements/find.py`: use `future_scope` and `example` to suggest the
    `out_of_scope` / `not_a_requirement` categories, **with the reason shown**
- Tests:
  - `tests/test_profile_section_purpose.py`: verification accepts and rejects.
  - `tests/test_extract_section_label.py`: facts get the label.
  - `tests/test_requirements.py`: an added case.
  - Use the existing fakes (dispatch on schema type).

- [ ] **Step 1:** Write the failing tests for the profile verification:
  - a non-heading block → rejected;
  - an unknown purpose → rejected;
  - a valid claim → verified.
- [ ] **Step 2:** Implement the verification in `profile.py`, next to the existing
  claim-type checks (`:119-368`).
- [ ] **Step 3:** Write the fact-label test: a fact in a block under a heading with purpose
  `future_scope` gets `labels["section_purpose"] == "future_scope"`.
- [ ] **Step 4:** Implement the label in `s04_extract`. Read the profile claims once per run.
- [ ] **Step 5:** Write the requirements test: a `future_scope` fact is suggested as
  `out_of_scope` with a reason. Then implement it.
- [ ] **Step 6:** Run `uv run pytest -q`, ruff and mypy. Then run the **S0 scorecard**:
  `scope.accuracy` should rise, and nothing else may drop.

### Task 8.3: Requirement types v5 (config only)

- [ ] **Step 1:** Create `modules/requirements/requirement_kinds_v5.json`: copy v4, then
  add subtypes:
  - security: authentication, authorization, audit, data_protection, session;
  - non_functional: performance, availability, usability, accessibility, scalability;
  - a `"multi_label": true` field.

  Keep every v4 kind, so old sets still load.
- [ ] **Step 2:** If `load_requirement_kinds` (`config.py:80`) cannot read subtypes or
  `multi_label`, extend it. Write a test for the extension first, in
  `tests/test_requirement_kinds.py`: v5 loads, v4 still loads, and subtypes are exposed.
- [ ] **Step 3:** In `acceptance/targets.py` `requirement_targets` (`:161`), map the
  subtypes to targets through `ac_types_v1.json`, without hard-coding in Python:
  - `authorization` → `wrong_role_refused`
  - `performance` → `limit`
  - `audit` → `record_written`

  Bump the file to `ac_types_v2.json` and add a test.
- [ ] **Step 4:** Switch the setting (`req_kinds_file`) on a test project, then run the S0
  scorecard.

### Task 8.4: Document roles and links

**Files:**
- Create:
  - `modules/document_understanding/sets/models.py`, `sets/service.py`, `sets/api.py`,
    `sets/prompts.py`
  - `migrations/versions/0051_document_roles_links.py`
- Modify:
  - `main.py` (`include_router`)
  - s01 register: after `register_document`, enqueue the role suggestion
  - Node `brdV2.ts` allowlist
  - the frontend `v2-document-tab.tsx`

- [ ] **Step 1: Pure function and its tests.**
  - `verify_suggestion(doc: DocFacts, others: list[DocFacts], s: RoleSuggestion) -> list[str]`
    returns its problems as a list.
  - Code checks:
    - `supersedes` needs the same title stem and a later version or date;
    - `duplicate_of` needs an equal sha256 or text similarity above the configured
      threshold;
    - `annex_of` needs the annex to be cited by ID or title in the target.
  - Write the test table first, then implement.
- [ ] **Step 2: Celery task `documents.classify`.**
  - It calls the AI with the first pages, the title and the existing documents' profiles,
    then `verify_suggestion`, then stores the rows with status `suggested`.
  - Test it with a fake provider.
- [ ] **Step 3: Routes.**
  - `GET /projects/{project_id}/document-set`: documents with role and links.
  - `POST /document-roles/{id}/confirm`.
  - `POST /document-links/{id}/confirm|reject`.
  - Add API tests.
- [ ] **Step 4: Node.** Add allowlist rules, plus a role table on the Document tab with
  Confirm and Reject.

### Task 8.5: Cross-document reconcile

**Files:**
- Modify: `s05_reconcile` (candidate gathering) and `s07_global_reasoning` (reads linked
  packages)
- Test: `tests/test_reconcile_cross_document.py`

- [ ] **Step 1: Write the test.** Two documents linked `annex_of` (confirmed), with
  conflicting limit facts. Reconcile must:
  - produce one contradiction with proofs from both documents;
  - **not merge** them;
  - **not touch** facts from documents whose link is only `suggested`.
- [ ] **Step 2: Implement it.**
  - Candidate gathering adds facts from the published packages of confirmed linked
    documents. It reuses the existing match and merge code and the "contradictions go to a
    person" rule (decision 0025).
  - A `supersedes` link excludes the older document from candidates.
- [ ] **Step 3:** Run the tests and the S0 scorecard. Add a 6th reference set (BRD + annex)
  for this case.
- [ ] **Step 4: Checkpoint.**

**Testers check (S8):**
- Upload a BRD, an annex and an older BRD version: the roles and links are suggested, and
  you confirm them.
- The limit conflict shows both sources.
- The "Phase 2 ideas" section shows "future scope" with a reason, and its items are out of
  scope.
- Security requirements show subtypes, and authorization requirements get a "wrong role
  refused" criterion.

---

# STAGE S9: Governance (phase 21)

## Requirements

| ID | Requirement | Acceptance criterion |
|---|---|---|
| R9.1 | Items whose type is in `governance_two_person_kinds` (default: security, compliance) need **two approvals from two different people, neither the author** | The first approval leaves `pending_second`; the second approval by another user approves it |
| R9.2 | **Waivers**: a person waives a finding or blocking question with a reason and an expiry date; a waived blocking finding no longer blocks approval | Approve works while the waiver is active |
| R9.3 | An expired waiver reopens automatically: the item becomes `needs_re_review` and the finding blocks again | The daily job flips it the day after expiry |
| R9.4 | Audit export: every review action as JSON Lines, hash-chained and signed with HMAC (the same shared secret as the Node header) | Changing one line breaks verification from that line on |
| R9.5 | Comments and assignment on any item | Assign UC3 to a BA; it appears in their "Assigned to me" list |

## Code implementation

### Task 9.1: Decision record 0086 (gate)

- [ ] Write `docs/decisions/0086-two-person-approval-waivers-audit.md`. It covers:
  - the risky kinds setting;
  - approvals as rows, not a status flag;
  - the waiver table and the expiry job;
  - the audit chain format;
  - where comments live: one generic `item_comments` table keyed by
    (`item_kind`, `item_id`).

  Get approval.

### Task 9.2: Pure governance rules

**Files:**
- Create: `python/ai-service/src/ai_service/governance/rules.py`
- Test: `python/ai-service/tests/test_governance_rules.py`

- [ ] **Step 1: Write the failing test**

```python
import datetime as dt
import uuid

from ai_service.governance.rules import (
    Approval, Waiver, approval_state, audit_chain, needs_two, verify_chain, waiver_active,
)

A, B, C = (uuid.uuid4().hex for _ in range(3))


def test_needs_two_only_for_risky_kinds() -> None:
    risky = frozenset({"security", "compliance"})
    assert needs_two({"functional", "security"}, risky)
    assert not needs_two({"functional"}, risky)


def test_two_distinct_non_author_approvals() -> None:
    one = [Approval(user=B)]
    assert approval_state(one, author=A, required=2) == "pending_second"
    assert approval_state(one + [Approval(user=B)], author=A, required=2) == "pending_second"
    assert approval_state(one + [Approval(user=A)], author=A, required=2) == "pending_second"
    assert approval_state(one + [Approval(user=C)], author=A, required=2) == "approved"
    assert approval_state([], author=A, required=1) == "pending"


def test_waiver_expiry_is_inclusive() -> None:
    w = Waiver(expires_on=dt.date(2027, 3, 31), revoked=False)
    assert waiver_active(w, dt.date(2027, 3, 31))
    assert not waiver_active(w, dt.date(2027, 4, 1))
    assert not waiver_active(Waiver(expires_on=dt.date(2027, 3, 31), revoked=True), dt.date(2027, 1, 1))


def test_audit_chain_detects_tampering() -> None:
    records = [{"a": 1}, {"a": 2}, {"a": 3}]
    lines = audit_chain(records, key=b"k")
    assert verify_chain(lines, key=b"k") == -1
    tampered = lines[:1] + [lines[1].replace('"a": 2', '"a": 9')] + lines[2:]
    assert verify_chain(tampered, key=b"k") == 1
```

- [ ] **Step 2:** Run it and expect it to fail, because the module does not exist.
- [ ] **Step 3: Implement it.**

```python
# src/ai_service/governance/rules.py
"""Two-person approval, waivers and the audit chain (decision 0086). Pure."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True)
class Approval:
    user: str


@dataclass(frozen=True)
class Waiver:
    expires_on: dt.date
    revoked: bool


def needs_two(kinds: set[str], risky: frozenset[str]) -> bool:
    return bool(kinds & risky)


def approval_state(
    approvals: list[Approval], author: str, required: int
) -> Literal["pending", "pending_second", "approved"]:
    distinct = {a.user for a in approvals if a.user != author}
    if len(distinct) >= required:
        return "approved"
    return "pending_second" if distinct else "pending"


def waiver_active(w: Waiver, today: dt.date) -> bool:
    return not w.revoked and today <= w.expires_on


def _line(record: dict[str, Any], prev: str, key: bytes) -> str:
    body = json.dumps(record, sort_keys=True, ensure_ascii=False)
    mac = hmac.new(key, f"{prev}\n{body}".encode(), hashlib.sha256).hexdigest()
    return json.dumps({"prev": prev, "record": record, "mac": mac}, sort_keys=True,
                      ensure_ascii=False)


def audit_chain(records: list[dict[str, Any]], key: bytes) -> list[str]:
    lines: list[str] = []
    prev = "0" * 64
    for record in records:
        line = _line(record, prev, key)
        lines.append(line)
        prev = json.loads(line)["mac"]
    return lines


def verify_chain(lines: list[str], key: bytes) -> int:
    """Return -1 if valid, else the index of the first bad line."""
    prev = "0" * 64
    for i, raw in enumerate(lines):
        item = json.loads(raw)
        if item.get("prev") != prev or _line(item["record"], prev, key) != raw:
            return i
        prev = item["mac"]
    return -1
```

- [ ] **Step 4:** Run it and expect it to pass.

  > The tamper test edits `'"a": 2'`. `json.dumps` with `sort_keys=True` writes `"a": 2`, so
  > the replacement hits. If it does not, assert on `verify_chain` after mutating the parsed
  > record instead.

### Task 9.3: Tables, gates, job, routes

**Files:**
- Create:
  - `governance/models.py`: `item_approvals`, `waivers`, `item_comments`, `item_assignments`
  - `governance/api.py`, `governance/tasks.py`
  - `migrations/versions/0052_governance.py`
- Modify:
  - the approve paths in `requirements/review.py`, `use_cases/review.py`,
    `acceptance/review.py` and `test_cases/review.py`
  - `jobs/celery_app.py` (daily beat for `governance.expire_waivers`)
  - `config.py` (`governance_two_person_kinds: list[str] = ["security", "compliance"]`)
  - Node allowlist and UI

- [ ] **Step 1: Write API tests:**
  - a security requirement goes to `pending_second` after one approval and is approved
    after a second, different user;
  - the author cannot be the second approver;
  - an active waiver lets a blocking item be approved;
  - the expiry job flips `needs_re_review` and the finding blocks again;
  - the audit export verifies;
  - comments and assignment work, and "assigned to me" filters correctly.
- [ ] **Step 2:** Run them and expect them to fail.
- [ ] **Step 3: Implement it.**
  - The approve paths call one shared helper, `governance.service.approve(item_kind,
    item_id, ctx)`. It records the approval row, computes `approval_state` and sets the
    item's status to `approved` only when the state is `approved`.
  - The S5 blocking gate skips findings that have an active waiver.
  - The audit export is
    `GET /projects/{project_id}/audit.jsonl?from=&to=`: review rows from all modules,
    ordered by time, through `audit_chain` with `settings.shared_secret`.
- [ ] **Step 4: Node.**
  - Allowlist rules.
  - "Needs second approval", Waive (reason + date picker) and Comment / Assign controls in
    `v2-review-controls.tsx`.
  - An "Assigned to me" filter in `v2-filter-bar.tsx`.
- [ ] **Step 5:** Run all suites, ruff, mypy and typecheck.
- [ ] **Step 6: Checkpoint.**

**Testers check (S9):**
- A security requirement needs two different approvers.
- A waiver set to expire yesterday reopens the item after the daily job.
- Download the audit file, edit one line, and verification reports that line.
- Assignments appear in "Assigned to me".

---

## 5. Coverage check: every phase is handled

| Phase | Covered by |
|---|---|
| 1 Intake | S8 (roles, links, sets) |
| 2 Reading + privacy | built + **S1** |
| 3 Context map | built |
| 4 Section purpose | **S8 Task 8.2** |
| 5 Facts | built (+ S8 labels) |
| 6 Duplicates/conflicts | built + **S8 Task 8.5** (cross-file) |
| 7 Independent check | built |
| 8 Requirements | built + **S8 Task 8.3** (types v5) |
| 9 Quality + questions | **S5** |
| 10 Use cases | built (+ S9 two-person) |
| 11 Acceptance criteria | built (+ S8 subtype targets) |
| 12 Test ideas | **S6 Tasks 6.2–6.3** |
| 13 Test cases + Gherkin + bindings | built + **S2**, **S6 Tasks 6.4–6.5** |
| 14 Test data | **S2** + S6 binding `needs_data` |
| 15 Planning/scheduling | **S3** |
| 16 Execution | built + **S4** (safe healing) |
| 17 Defects | **S4** (drafts, flaky) + Node plan Stage 4 |
| 18 Reports/traceability | **S7** |
| 19 Gap analysis | **S7** (Node plan Stage 6) |
| 20 Change management | **S2 R2.4** + **S7 R7.4** |
| 21 Roles/approvals/audit | Node plan Stage 7 + **S9** |
| 22 Quality measurement | **S0** (+ re-run in every Python stage) |

## 6. Timeline (one Python developer + one Node developer)

| Weeks | Python | Node | Testers get |
|---|---|---|---|
| 1–2 | S0, S1 | S2 (Node plan S1) | Scorecard; masking; chain export |
| 3–4 | 0078 + delivery support | S2 (Node plan S2) | Python cases runnable in Node |
| 5–6 | S5 | S3 | Questions loop; Test Lab with approved schedules |
| 7–8 | S6 (6.1–6.4) | S4 | Idea selection, Gherkin; safe healing, draft defects |
| 9–10 | S8 (8.1–8.3) | S6 (6.5), S7 | Bindings, reports, trace, gaps; section purpose, types v5 |
| 11–13 | S8 (8.4–8.5) | Node plan S7 (navigation) | Document sets, cross-file conflicts |
| 14–15 | S9 | S9 UI | Two-person approval, waivers, audit |

## 7. Open questions (each blocks only its own stage)

1. **S0:** which 5 BRDs, which testers write the answers, and do the proposed targets hold?
2. **S1:** mask only, or also block upload when secrets are found?
3. **S4:** should `propose` heal mode become the default for **all** projects after a trial?
4. **S5:** do customer answers need a reviewer's sign-off before they clear a blocking
   question?
5. **S6:** the default number of ideas per criterion (3?). Should Gherkin keywords follow the
   document language?
6. **S9:** which types need two approvers, beyond security and compliance (payments?)?
