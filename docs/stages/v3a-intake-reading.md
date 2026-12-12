# Stage V3a: Intake and reading (phases 1 and 2)

- **Status:** Approved on 2026-12-12 by the user, together with decision 0016.
- **Date:** 2026-12-12
- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md`, Stage V3, sub-stage V3a
  (Tasks 3a.1 and 3a.2)
- **Decision record:** `docs/decisions/0016-intake-parsing-blocks.md`
- **Effort in the plan:** 4 weeks. About the same here: the AI structure check moves to
  V3b (0016 P7), and the quarantine wiring and the smaller parse image come in (P5, P6).

## Goal

Any customer file becomes clean, positioned text: blocks with page, heading path and
character offsets, which every later step can quote as proof.

At the end of V3a a tester can:

- see which file types the upload accepts, and be refused a wrong or too large file;
- upload a BRD (from the project's Requirements page, or in step 2 of New project) and
  watch it being read, with live progress;
- upload the same file again and be told "already uploaded";
- upload `Checkout_BRD_v4.2.pdf` after `Checkout_BRD_v4.1.pdf` and see version 2 of one
  document in the version history, and choose "new document" instead if it is not one;
- open the reading view: pages, headings and text, with warnings where text may be lost,
  OCR was used, or tracked changes were accepted;
- upload a file that contains a password and see it wait in quarantine; release or reject
  it as a BA;
- delete the newest version, and not an older one.

## Requirements

| ID | Requirement | How we know it is done |
|---|---|---|
| R3a.1 | Upload by SHA-256 and title stem: duplicate, new version or new document; the person can override; only the newest version can be deleted (P1) | The plan's tests: `title_stem`, `decide_upload`, `can_delete_version`; an API test of all three answers, the override and the 409 |
| R3a.2 | Readers produce blocks with page, heading path and offsets; DOCX tracked changes accepted and nested tables read; PDF OCR up to the limit, else `requires_review`; TXT, MD, CSV and XLSX too (P2, P4) | Every block's text equals the version text at its offsets; golden files for each type |
| R3a.2b | The text-kept check warns when words of the file are missing from the blocks (P4) | A made-up file with a dropped passage gives `parser_text_lost` naming it |
| R3a.4 | Quarantine runs on the extracted text; release and reject by `manage_requirements`; per version (P6) | A file with a secret is `quarantined`; release → `released`; a tester gets 403 |
| R3a.5 | Accepted types and limits from settings, served at `GET /documents/accepted-types`; type checked from content; size and ZIP limits (P2) | A renamed `.exe` → 415; 51 MB → 413; a zip bomb → refused; the dialog lists exactly the served types |
| R3a.6 | The parse runs as a job on the `documents` queue with SSE progress, time and memory limits, and no network use by Docling (P5) | A job test with the fake parser; the image runs a parse with the network off |
| R3a.3 | The AI structure check | **Moved to V3b** (0016 P7) |

## Tasks

Each task: write the tests first, see them fail, implement, then run pytest, ruff, ruff
format and mypy (and the web typecheck and tests when the web changes).

### Task 3a.0: Decision 0016 and this sheet

Approval gate. No code before it.

### Task 3a.1: Pure upload and block rules

As the plan: `modules/documents/versions.py` (`title_stem`, `decide_upload`,
`can_delete_version`) and `stages/s02_parse/blocks.py` (`RawItem`, `Block`,
`build_blocks`, `parse_status`), with the plan's tests. Plus the pure parts of 0016:
content type checks and ZIP limits (`modules/documents/filetypes.py`), the text-kept
measure (`s02_parse/coverage.py`), and the TXT and CSV readers.

**Done 2026-12-12.** The plan's tests pass as written, plus tests for title stems that only
look like versions (`V02.5` is removed; `Release v2 notes` keeps `v2`), level and flags on
blocks (`flags` such as `from_figure` travel from reader to block), the file checks
(`filetypes.py`: signature, Office package part, UTF-8 or UTF-16 text, ZIP limits; XLS and
DOC refused), the text-kept measure (`coverage.py`, words compared in order in any script,
missing passages named) and the readers (`text.py`). In TXT, a numbered line is a heading
only at the start of a block and without a closing full stop; `1.` starts a list item.

### Task 3a.2: Tables, storage and routes

Migration `0005` (P3); stores (memory and SQL); routes:
`GET /documents/accepted-types`, `POST /projects/{project_id}/documents` (multipart;
override field), `GET /projects/{project_id}/documents`, `GET /documents/{id}/versions`,
`GET /document-versions/{id}/blocks` (paged), `GET /document-versions/{id}/file`
(download), `DELETE /document-versions/{id}`, and the quarantine `release` and `reject`.
Settings for P2, P4 and P5. API tests with the fake stores; live store and migration
tests.

**Done 2026-12-12.** Migration `0005` (`documents`, `document_versions`, `blocks`);
`modules/documents/` `store.py` (contract), `memory.py`, `sql.py`, `models.py`, `api.py`;
`storage/memory.py` (in-memory files for tests). Decisions made while building:
- Routes without a project in the path take it from `X-Project-Id`, as the job routes do;
  an item of another project is "not found".
- The file key uses the version id, not its number: the file is stored before the row
  exists, so a row never points at a missing file.
- Release and reject need `If-Match` with the version's `revision` (Task 1.6). Upload,
  delete, release and reject write an audit row in the same transaction
  (`audit.audit_row`).
- The download is always an attachment, never shown inside the app's pages.
- Blocks come in pages of up to 1,000 (default 200), ordered by position.
- The upload queues `documents.parse`; the worker that runs it is Task 3a.3. Until then
  the running stack is not rebuilt with this code.
- Settings for P2, P4 and P5 are in `config.py` and `.env.example`; nginx allows 51 MB.

### Task 3a.3: Parse worker and Docling readers

`jobs/parse_worker.py`; `s02_parse/docx.py` (tracked changes, nested tables),
`s02_parse/pdf.py` (text layer, OCR limit), `s02_parse/docling_reader.py` (XLSX, MD);
quarantine after parsing. Golden-file tests first (marker `parse`, run in the parse
image). Parse image: CPU-only PyTorch, models built in, offline at run time; worker
limits in Compose and Celery.

**Done 2026-12-12.**
`jobs/parse_worker.py` (task `documents.parse`); `s02_parse/read.py` (one entry point,
text-kept check, quarantine), `docling_reader.py` (DOCX, PDF, XLSX, MD),
`tracked_changes.py`, `word_tables.py`. TXT and CSV stay with our own readers. Six
made-up fixtures with golden files in `tests/fixtures/documents/`. Decisions made while
building:
- One `docling_reader.py` instead of separate `docx.py` and `pdf.py`: Docling reads every
  type; only Word tracked changes and deep tables need our own code.
- Tracked changes are resolved in the Word XML before Docling reads it, innermost change
  first (a deletion inside an insertion was found in the real BRS).
- A table inside a table cell is written right after the row that holds it. Docling drops
  some tables two levels deep (the real BRS has two); their rows come from the Word XML,
  and only when Docling and the XML agree on how many tables there are (else warning
  `nested_tables_unmatched`).
- A PDF reads once without OCR; OCR runs only when the pages without text are within the
  limit (else warning `ocr_limit_exceeded` and review). The PDF text-kept check compares
  with Docling's own text, as there is no other text source.
- torch and torchvision are named in the `parse` extra so the CPU-only index applies. The
  parse image is 4.52 GB (the old one 10.7 GB; the sheet guessed about 3 GB).
- Compose: the documents worker runs one document at a time, is replaced after
  `TZ_PARSE_MAX_DOCUMENTS_PER_WORKER` documents, and has a 6 GB memory limit.
- The real BRS (offline, in the parse image): parsed in about 4 s, 473 blocks, text kept
  100%, no quarantine, offsets right.
- Docling 2.158 can also read XLS and DOC. Decision 0016 leaves them out; adding them
  would need a new decision.
- End to end in the rebuilt stack: the BRS and the six fixtures upload and parse (BRS
  15 s, the scanned PDF 12 s with OCR, the rest about 1 s); a re-upload is a duplicate; a
  file with a secret is quarantined and can be released; `.exe` is refused (415); the
  worker used 1.4 GB of its 6 GB. Files sharing a title stem (`checkout.pdf`,
  `checkout.md`) become versions of one document, as P1 says; the person can override.
- A file over the limit is refused by nginx with its own HTML 413 page, not a problem
  details answer; the screens (Task 3a.4) check the size before sending.

### Task 3a.4: Screens

Requirements page, step 1 (`design/mockups/requirements.html`): the source document card,
"Upload new version", version history, Download, the reading view (pages, headings,
blocks, warnings, quarantine banner with Release and Reject). New project, step 2: the
optional upload. The upload dialog: accepted types from the server, the override choice,
live progress. Testing Library tests for each.

**Done 2026-12-12.** `web/src/pages/requirements/` (`Requirements.tsx`, `upload.tsx`,
`words.ts`) and step 2 in the New project dialog; 33 new web tests. Decisions made while
building:
- Live progress is the parse job's step ("Reading the document", "Saving 471 blocks"),
  asked for every second until the job ends. The upload itself has no byte count: the
  browser's `fetch` does not report one, and files are at most 50 MB.
- The dialog checks the type and size before sending, against the server's list. A 413
  from nginx (an HTML page) is shown as "The file is too large to upload."
- Download fetches the file and saves it: a plain link cannot carry `X-Project-Id`.
- The reading view shows blocks 200 at a time ("Show more"), page markers, the headings
  as an outline, the warnings in plain words, and the quarantine banner. Release and
  Reject send `If-Match`; only roles with `manage_requirements` see them.
- New project, step 2: the file is uploaded once the project exists, and the
  Requirements page opens. If the upload is refused, the project stays, the dialog says
  so, and offers "Upload again" or "Open the project".
- A project with several documents shows a "Showing document" choice. Deleting the
  newest version (P1) has its route but no button yet: the mockup shows none.
- Codes shown in plain words (`words.ts`) are the API's format codes; an unknown code is
  shown as it is.

### Task 3a.5: Stage check

Upload the BRS from `corpus/retail-brs/` and the made-up files in the running stack; the
text-kept check shows no lost text; re-upload says "already uploaded"; a new version shows
in the history. The scorecard is run (it has no V3a measure yet, so it must simply not
regress).

**Done 2026-12-12.** In the running stack (all images rebuilt):
- The BRS of `corpus/retail-brs/` (the same file, same SHA-256) and the six made-up files
  upload and are read; the BRS keeps 100% of its text (473 blocks, 15 s), the scanned PDF
  uses OCR. Re-upload: "duplicate". `Checkout_BRD_v4.1` then `v4.2`: version 2 of one
  document; "new document" overrides it. Deleting an older version: 409 `not_newest`;
  the newest: 204, and the history shows v1 again (the next upload is v3: numbers are
  never reused). A file with a secret is quarantined and released. `.exe`: 415; 51 MB:
  413. The job's SSE stream reports progress to "succeeded".
- Scorecard: `--check-corpus` OK; no set has a `produced.json` yet (that comes with
  V3b), so there is nothing that could regress; `--baseline` exits 2 for that reason, as
  at the end of V2.
- Gates: pytest 383 passed (7 skipped), safety 5 passed (6 skipped for later stages),
  ruff, ruff format and mypy clean; `parse` tests 11 passed in the parse image; live
  tests 30 passed; web typecheck clean and 101 tests passed. CI runs all of these except
  the `parse` tests, which need the parse image; they run here by hand. CI itself runs
  when the branch is pushed.
- R3a.6 "no network use by Docling" was checked by running the image with the network
  off; there is no automated test for it.
- Not yet done by a person: the screens by hand in a browser.

## What was read in the reference, and what V3 does differently

Read in `Testpilot-Python/.../docs/decisions/` (to learn, nothing copied):

| Reference record | What V3 takes | What V3 does differently |
|---|---|---|
| 0003 Tesseract OCR | OCR only for pages with no text layer; English first | OCR page limit and `requires_review` (plan) |
| 0006 Parser info on the run | Parser and OCR versions are recorded | Kept on the version in V3a; run records come in V3b |
| 0007 Docling setup | Local models, built into the image, no remote services; own TXT reader; never use Docling's shape downstream | CPU-only PyTorch for a smaller image; CSV reader too |
| 0015 LLM structure check | The AI may only change heading levels and splits; code checks every proposal | Built in V3b, after the run records (0016 P7) |
| 0051 Figure text is evidence | Diagram text is kept as blocks | Flag `from_figure` on the block |
| 0063 Dynamic vocabulary and language | No fixed content lists; OCR languages are settings | Same |
| 0075 Accept tracked changes; text-kept check 0.98 | Same, with counts and warnings | Same |
| 0076 Nested tables from XML | Same | Same |

## Containers

- `tzv3-worker-documents`: rebuilt smaller (CPU-only PyTorch), with Docling models built
  in, one document at a time, restarted after 20, a 6 GB memory limit, a time limit per
  document.
- `tzv3-api`: the upload size limit is also applied by nginx in `tzv3-web`
  (`client_max_body_size`).

## Risks

- **Real documents vary.** One BRS and made-up files cannot cover every layout; the
  text-kept check and warnings make losses visible rather than silent.
- **Docling and PyTorch are large.** The CPU-only change must be checked on a full parse
  before it replaces the current image.
- **OCR quality** is only English and only as good as the scan; OCR blocks are flagged so
  later steps can treat their wording with care.

## Done when

- Every requirement above has a passing test.
- pytest, ruff, ruff format, mypy, the web typecheck and the web tests pass, locally and
  in CI; the `parse` tests pass in the parse image.
- The live migration test for `0005` passes against the Docker stack.
- The testers' check at the top of this sheet works by hand in the running stack, with the
  real BRS.

## Approval

- [x] Approved by the user on 2026-12-12.
