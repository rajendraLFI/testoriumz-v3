# 0002: The scorecard

- **Status:** Accepted on 2026-12-12 by the user, with the answers below.
- **Date:** 2026-12-12
- **Stage:** V2 (Measure and privacy)
- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md`, Stage V2, Tasks 2.0a, 2.0b, 2.1
- **Builds on:** decision 0001 (no new dependency); the reference product's decision 0079
  (read, not copied)
- **Stage sheet:** `docs/stages/v2-measure-privacy.md`

## Context

The AI stages (V3a to V3g, V8, V10) will change prompts, models and rules many times.
Without a fixed measure we cannot tell whether a change made the output better or worse.
The scorecard compares what TestoriumZ produced for a document set with a reference that
testers wrote by hand, and stops a stage when a number gets worse.

It is built **before** the AI stages, so their first run already has a baseline.

## Decisions

### S1: Where it lives

The plan puts the scorecard in `backend/scripts/`. This record moves it into the package,
as `testoriumz.scorecard` (`core.py`, `measures.py`, `corpus.py`, `__main__.py`), run as:

```
uv run python -m testoriumz.scorecard [--set <name>] [--baseline] [--write-baseline]
uv run python -m testoriumz.scorecard --check-corpus
```

Reasons: ruff and strict mypy already cover `src/`; the tests import it without path
tricks; it ships inside the API image, so it can be run next to the real data. The
functions and their behaviour are the plan's (`Item`, `match_items`, `score`,
`regressions`, `precision_recall`, `accuracy`, `edit_ratio`).

### S2: The reference corpus

- A **document set** is a folder: the documents themselves, plus `expected.json`, the
  testers' answer. The keys are the plan's (`documents`, `sections`, `requirements`,
  `relations`, `contradictions`, `criteria`, `findings`). Every key is optional, so
  annotators add them stage by stage.
- `--check-corpus` validates every `expected.json`: unknown keys, wrong shapes, empty
  quotes, and, once the vocabulary files for them exist, unknown document roles, relation
  types and finding types (read from `vocab/data/*.json`, never listed in code).
- **At least five sets, from different industries** (R2.2). Each annotation is checked by
  a second tester, as in the reference product.
- **Where the corpus is kept** (decided by the user on 2026-12-12): in **MinIO**
  (`tzv3-storage`), never in the application folder or in git. Each set is under
  `corpus/<set>/` in the app's bucket: the documents, `expected.json`, and the produced
  files and the baseline next to them. Real customer documents are often confidential;
  MinIO keeps them with the rest of the installation's data.
- The tests build their small made-up example inside the test code, so no document file
  is committed at all. `ObjectStore` gets a `list_keys(prefix)` method to find the sets.

### S3: What is compared

- The **produced** side is a folder with one `produced.json` per set, with the same keys
  as `expected.json`. Each AI stage adds an exporter for its own key; V2 defines the format
  and builds a hand-made example for the tests.
- **Matching requirements.** Each produced item matches at most one expected item, in
  three passes (the user asked on 2026-12-12 that matching use the actors):
  1. by the customer's own ID (`FR-12`; trimmed, case ignored);
  2. by the quote after `normalise` and case folding (the plan's rule);
  3. by **the same actor and overlapping wording**: both items name the same actor
     (normalised, case ignored), and the shorter quote is contained in the longer one or
     they share at least 60 % of their words. This catches the AI quoting a whole sentence
     where the annotator marked one clause.
  The third pass needs the actor on both sides: annotators may give `actor` per
  requirement in `expected.json`, and V3d extracts the actor of every requirement (R3.7).
  Pairs found only by pass 3 are counted separately, so we can see how much they add.
- **Actor correct** is reported for every matched pair that has an actor on both sides.
- Matching is plain code, never an AI judge: the scorecard must give the same number for
  the same files every time.
- **Understanding the document** (finding the actors, and which requirement belongs to
  which actor) is the job of the AI stages, V3b (context map) and V3d (requirements). The
  scorecard checks how well they did it.

### S4: Measures

One pure function each, one line each in the report (R2.3). A measure is shown only when
its reference key and the stage that produces its data both exist.

| Measure | Function | Better | Target | From |
|---|---|---|---|---|
| Requirement recall | `score` | higher | ≥ 0.90 | V3d |
| Requirement precision | `score` | higher | ≥ 0.85 | V3d |
| Proof correct (quote found in the document) | `score` | higher | ≥ 0.98 | V3d |
| Invented as stated (count) | `score` | lower | = 0 | V3d |
| Actor correct | `accuracy` over matched pairs | higher | ≥ 0.90 | V3d |
| Contradiction recall | `precision_recall` | higher | none yet | V3c |
| Criteria-dimension coverage | `precision_recall` | higher | none yet | V3f |
| Human edit distance | `edit_ratio` | lower | none yet | V3d |
| The later measures of the plan's table | as listed | | none yet | V4 to V10 |

"None yet" means the first real run sets the baseline, and a target is agreed afterwards
in this record.

**Why these targets** (the user asked on 2026-12-12 for them to be decided here):
- **Invented = 0** is the one hard rule: a requirement the document does not contain, shown
  as if it were written there, misleads every later step (cases, runs, defects).
- **Proof correct ≥ 0.98:** code checks every quote against the document (`verify_quote`),
  so a wrong proof should almost never survive; 0.98 leaves room only for odd text such as
  scanned pages.
- **Recall ≥ 0.90 before precision ≥ 0.85:** a missed requirement is never tested, and
  nobody notices; an extra one is seen and rejected by the BA in review. So missing costs
  more than over-finding.
- **Actor correct ≥ 0.90:** use cases and test roles are built from the actor.
- The targets are **reported**, not blocking, until at least five sets exist: one document
  is too small to judge a model by. What blocks a stage is the regression gate (S5).

### S5: The report and the gate

- One table: one row per document set and one **total** row (items added up over all
  sets, not an average of averages), one column per measure, and the target next to it.
- `--write-baseline <file>` saves the current numbers; it is the only way the baseline
  changes, so a worse result can never become the baseline by accident.
- `--baseline` compares with the saved baseline: a measure that got worse by more than
  the **tolerance (0.02)** **and** by more than one item, or that disappeared, is a
  regression. For "invented as stated" any increase is a regression. The command then
  exits 1.
- **Why "and more than one item":** on a single document of 50 requirements, one item is
  already 0.02, so the plain tolerance would stop a stage for one borderline item. With
  five or more sets the item rule rarely matters.
- **When it runs:** at the end of every stage that touches documents or AI (CLAUDE.md).
  It needs real AI runs, which cost money and need the API key, so it does **not** run on
  every pull request. CI runs its unit tests and `--check-corpus` on the sample set.

## Answers from the user (2026-12-12)

1. The corpus is stored in MinIO, not in the application folder or git (S2).
2. Matching uses the actors (S3, pass 3).
3. The targets and the tolerance are decided in this record (S4, S5).
4. The user will provide **one BRS document** to start. It is enough to build V2 and to
   take a first baseline. The plan asks for five sets from different industries; until
   they exist, the targets are reported, not blocking (S4), because a rule tuned on one
   document may not work for others (CLAUDE.md: any BRD, any industry).

## Still open

- **Who writes the answer sheet** (`expected.json`) for the BRS: a BA or tester, checked
  by a second person. The AI must not write it, or the scorecard would measure the AI
  against itself. V2 provides a short guide and a blank template.

## Consequences

- Every AI stage must add an exporter for the keys it produces, and run the scorecard
  before it is called done.
- A stage that makes a number worse is not done until it is fixed, or until the user
  accepts the new baseline on purpose.
