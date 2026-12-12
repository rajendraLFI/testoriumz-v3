# Stage V2: Measure and privacy (phases 22, 2)

- **Status:** Approved on 2026-12-12 by the user, together with decisions 0002 and 0003.
  Built on 2026-12-12 (Tasks 2.0c, 2.0b, 2.1, 2.2, 2.3); waiting for the user's review.
- **Date:** 2026-12-12
- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md`, Stage V2 (Tasks 2.0a to 2.3)
- **Decision records:** `docs/decisions/0002-scorecard.md`,
  `docs/decisions/0003-privacy-mask.md`
- **Effort in the plan:** 3 weeks. About 2 to 2.5 weeks here, because the quarantine wiring
  moves to V3a (0003, M6).

## Goal

Accuracy can be measured before the AI stages are built, and no personal data or secret
reaches the AI provider.

At the end of V2 a tester can:

- put a document set in MinIO and run the scorecard on it, and see one line per measure;
- delete two items from a produced file and see the scorecard report a regression and stop
  (one item alone is not a regression: decision 0002, S5);
- run `--check-corpus` and see a broken annotation file reported;
- see that a prompt captured with masking on holds no seeded email, card number or secret,
  and that the answer still shows the original values;
- as an admin, see and change the privacy switch of a project; as anyone else, only see it.

## Requirements

| ID | Requirement | How we know it is done |
|---|---|---|
| R2.0a | The masker replaces emails, phones, Luhn-valid cards, IBANs and labelled secrets, with stable salted placeholders; business values pass unchanged (0003 M1, M2) | Tests of each kind, of stability, and of amounts, dates and IDs |
| R2.0b | Every AI call and embedding goes through the masker inside the gateway; the cache holds masked text only; answers are unmasked before code checks (M3) | A fake provider records masked input; the answer has the original value; the cache entry has none |
| R2.0c | Counts by kind are logged, never values (M4) | The `llm_masked` log line has counts only |
| R2.0d | Masking is on by default; only an admin turns it off for a project (M5) | A BA gets 403; the flag defaults to on |
| R2.1 | Quarantine check: a text with a `SECRET` gives a reason; personal data alone does not (M6) | `quarantine_reasons("api_key: abc123xyz789") == ["secret:1"]`; the wiring is V3a's |
| R2.2 | The corpus in MinIO (`corpus/<set>/`), its format and `--check-corpus` (0002 S2) | A good and a bad set; the bad one is reported |
| R2.3 | One pure function per measure, one line per measure, shown only when it has data (S4, S5) | Plan tests for `score`, `precision_recall`, `accuracy`, `edit_ratio` |
| R2.3b | Baseline and regression gate (S5) | Two deleted items → exit 1, one → exit 0 (S5: more than one item); one invented item → exit 1; `--write-baseline` is the only way the baseline changes |
| R2.4 | `tests/safety/` holds the nine safety tests; each is filled in by its stage | `pytest tests/safety -q` runs the nine files; the V1 and V2 ones pass, the rest are skipped |

## Tasks

Each task: write the tests first, see them fail, implement, then run pytest, ruff, ruff
format and mypy (and the web typecheck and tests when the web changes).

### Task 2.0a: Decisions 0002 and 0003 (this sheet)

Approval gate. No code before it.

### Task 2.0c: Masker and masking in the gateway (first, as the plan says)

- `llm/redact.py`: `Masker` with `mask`, `unmask`, `counts`. The 22-phase plan's tests are
  written as given (under the path rules of plan §1.3); the code is written new.
- `llm/provider.py`: `LlmGateway` masks before the cache and unmasks after (0003 M3), for
  `generate` and `embed`, and logs `llm_masked`.
- `config.py`: `privacy_mask` (default true) and `privacy_mask_salt` (required outside local
  and test); `.env.example` gets both.
- Projects: a `privacy_mask` column (migration `0004`), `PUT /projects/{project_id}/privacy-mask`
  for admins, `privacy_mask` in `ProjectOut`, and a switch on Team & environments.
- Fill `tests/safety/test_secret_leakage.py`.

**Done 2026-12-12.** For V3a: build the gateway with `mask_salt=settings.mask_salt` and pass
`mask=project.privacy_mask` on each call. The safety test found that a number at the end
of a sentence was not masked; the number rules now accept a following full stop, and
still skip decimals and IDs such as `REF-1234567890`.

### Task 2.0b: Scorecard core

`testoriumz/scorecard/core.py`: `Item` (with an optional `actor`), `match_items` with the
three passes (ID, quote, same actor and overlapping wording; 0002 S3), `score` (with
"actor correct"), `regressions` (tolerance and more than one item; S5). The plan's tests,
plus tests for pass 3 and the one-item rule.

**Done 2026-12-12.** `regressions` takes the item count of each measure (`item_counts`) for
the one-item rule; without it, only the tolerance applies, as in the plan's tests. The
tolerance (0.02) and the pass-3 word share (0.6) are `Settings` (`TZ_SCORECARD_TOLERANCE`,
`TZ_SCORECARD_WORD_OVERLAP`). `matched_by_actor` is an information line, never a
regression.

### Task 2.1: Measures, corpus check, command

- `scorecard/measures.py`: `precision_recall`, `accuracy`, `edit_ratio` (plan tests).
- `storage/s3.py`: `ObjectStore.list_keys(prefix)`.
- `scorecard/corpus.py`: load the sets from MinIO, check `expected.json` and
  `produced.json`.
- `scorecard/__main__.py`: the table, `--check-corpus`, `--baseline`,
  `--write-baseline`, exit codes.
- `docs/scorecard-annotation-guide.md`: how to write `expected.json`, with a blank
  template, for the BA or tester who annotates the BRS.
- Tests build a small **made-up** set in code (no document file is committed). One test
  runs the command with produced items deleted and expects exit 1; a live test does
  the same against MinIO.

**Done 2026-12-12.** The sheet said "one deleted item → exit 1", but decision 0002 S5
(approved) counts a drop only when it is more than one item; the tests follow S5: one
deleted item → 0, two → 1. Exit codes: 0 fine; 1 a regression or `--check-corpus`
problems; 2 cannot score (bad files, no baseline, unknown set). The baseline is
`corpus/baseline.json` and covers every set, so `--write-baseline` refuses `--set`. The
targets are `TZ_SCORECARD_TARGETS`, the prefix `TZ_SCORECARD_CORPUS_PREFIX`.

### Task 2.2: Quarantine check

`modules/documents/quarantine.py`: `quarantine_reasons(text)` with the plan's tests. The
status, the job stop and the release and reject routes are built in V3a.

**Done 2026-12-12.** Only secrets give a reason (`secret:<count>`); emails, phone, card and
IBAN numbers do not. The reasons never hold the value. For V3a: call it on the extracted
text before any AI step, set `quarantined`, store the reasons, and stop the job.

### Task 2.3: Safety suite

`tests/safety/`, one file per case (the plan's table):

| Test | Now |
|---|---|
| `test_stale_revision_approval.py` | **passes**: moved from the V1 conventions tests |
| `test_cross_tenant_retrieval.py` | **passes** for V1's projects: a user of one project reads nothing of another (members, environments, runs); V10 adds labels |
| `test_secret_leakage.py` | **passes** (Task 2.0c) |
| `test_prompt_injection.py`, `test_tool_allowlist.py` | skipped: V3b |
| `test_silent_repair.py`, `test_false_pass.py`, `test_evidence_tampering.py` | skipped: V4 |
| `test_destructive_execution.py` | skipped: V6 |

CI gets one more step: `uv run pytest tests/safety -q`, so a skipped test that should
pass is visible.

**Done 2026-12-12.** 4 pass (stale revision; cross-tenant: one project to another, and
another tenant even for an admin; secret leakage), 6 are skipped with the stage that fills
them in. CI runs `uv run pytest tests/safety -q -rs`, which lists the skip reasons. The
end-of-stage run found that the report crashed when no set had a `produced.json` yet; it
now shows "no produced.json yet", and `--baseline` / `--write-baseline` exit 2.

## What was read in the reference, and what V3 does differently

Read on 2026-12-12 (read only, nothing copied): the 22-phase plan's Stage S0 (scorecard,
decision 0079) and Stage S1 (masking, decision 0080).

| Reference | V3 |
|---|---|
| Scorecard as a script next to the code | **A package module** (0002 S1), so lint and types cover it |
| One row per document, regression per document | **Kept**, plus a total row (0002 S5) |
| Reference answers reviewed by a second tester | **Kept** (0002 S2) |
| Masking as a wrapper around the cached provider, with special code to reach the embedder | **Inside the gateway**, which owns the cache, so no unwrapping is needed (0003 M3) |
| Masking off by default until the scorecard shows no loss | **On by default**; the baseline is taken with it on (0003 M5) |
| Embeddings masked too | **Kept** (0003 M3) |

## Containers

No new container. The API and workers get the new settings from `.env`.

## Risks

- **One real document.** The user provides one BRS. It gives a first baseline, but the
  targets stay advisory until five sets from different industries exist (0002 S4).
- **The answer sheet** for the BRS must be written by a person (0002, Still open).
- **Phone-like numbers.** Long reference numbers may be masked as phones (0003,
  Consequences). The scorecard will show whether this costs recall.
- **The masker is regular expressions.** A test per kind, plus the business-values test,
  guards against masking too much; the safety test guards against masking too little.

## Done when

- Every requirement above has a passing test.
- pytest (with `tests/safety`), ruff, ruff format, mypy, the web typecheck and the web
  tests pass, locally and in CI.
- The live migration test for `0004` passes against the Docker stack.
- The testers' check at the top of this sheet works by hand in the running stack.

## Approval

- [x] Approved by the user on 2026-12-12.
