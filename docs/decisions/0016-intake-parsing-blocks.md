# 0016: Intake, parsing and blocks

- **Status:** Accepted on 2026-12-12 by the user, with points 1 to 7 as proposed.
- **Date:** 2026-12-12
- **Stage:** V3a (Intake and reading)
- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md`, Stage V3, sub-stage V3a
  (Tasks 3a.1 and 3a.2); open question 15; screen decision S-8
- **Builds on:** 0001 (Docling and Tesseract in the parse image, uploads), 0003 (M6: the
  quarantine wiring is V3a's), 0002 (the scorecard corpus)
- **Stage sheet:** `docs/stages/v3a-intake-reading.md`

## Context

V3a turns any customer file into clean, positioned text: **blocks** with a page, a
heading path and character offsets. Every later step (understanding, requirements, use
cases, criteria, test cases) quotes these blocks as proof, so a lost or garbled passage
here becomes a missed or wrong requirement later.

What we found before writing this record:

- The parse image (`tzv3/worker-documents`) is **10.7 GB**: it carries the NVIDIA (GPU)
  builds of PyTorch, which a CPU server never uses.
- Docling's models are **not in the image**: the first parse would download them from the
  internet at run time.
- The documents worker has **no time or memory limits** yet.
- Only English OCR (`eng`) is installed.
- The user has one real BRS (`corpus/retail-brs/`); the plan asks for five reference BRDs.

## Decisions

### P1: Upload rules (R3a.1)

- Duplicate check by **SHA-256 within the project**. An identical file answers "already
  uploaded" with the existing document and version; nothing new is stored.
- Otherwise the **title stem** decides (file name without extension, version marker such
  as `v4.2` or `Version 3`, and copy counter such as `(2)`; separators and case ignored):
  the same stem as an existing document → a **new version** of it; else a **new document**.
  These are format rules for file names only.
- The person can override the choice in the upload dialog: "new document" or "new version
  of …".
- Only the **newest** version can be deleted. Deleting **hides** it (`deleted_at`): it
  leaves every list and its blocks are no longer used, but the row and the stored file
  stay for audit. Uploading the same file again afterwards counts as new.
- Capability: `manage_requirements` (BA, admin) uploads and deletes; `view` reads.

### P2: Accepted types and limits (open question 15, S-8)

| Type | Reader | Accepted |
|---|---|---|
| PDF | Docling, OCR for pages with no text layer | yes |
| DOCX | Docling, after tracked changes are accepted (P4) | yes |
| XLSX | Docling | yes |
| CSV | our own reader (standard library `csv`): one table, one block per row | yes |
| MD | Docling | yes |
| TXT | our own reader: underlined and numbered headings | yes |
| XLS, DOC (old binary Office files) | no approved reader | **no**: the dialog says "Save it as XLSX or DOCX" |

- The list lives in settings (`TZ_UPLOAD_ACCEPTED_TYPES`) and is served at
  `GET /documents/accepted-types`; the upload dialog shows only that list (S-8).
- **The type is checked from the content, not only the name**: a PDF starts with
  `%PDF-`; DOCX and XLSX are ZIP files with their own parts; CSV, MD and TXT must decode
  as text. A mismatch is refused (415).
- **Limits** (settings): file size `TZ_UPLOAD_MAX_BYTES` = 50 MB (larger → 413);
  `TZ_PARSE_OCR_PAGE_LIMIT` = 50 pages needing OCR (more → `requires_review`, the text
  layer pages are still read); ZIP files (DOCX, XLSX) at most 500 MB unpacked and 10,000
  parts, so a "zip bomb" is refused before parsing.

### P3: Where files and text live

- The file goes to MinIO with `put_once` under
  `projects/<project_id>/documents/<document_id>/<version>-<sha256>.<ext>`. The original
  file name is kept in the database only. Stored files are never changed.
- Tables (migration `0005`):

| Table | Columns |
|---|---|
| `documents` | `id`, `tenant_id`, `project_id`, `title`, `title_stem`, `created_by`, `created_at` |
| `document_versions` | `id`, `tenant_id`, `project_id`, `document_id`, `number`, `sha256`, `file_key`, `file_name`, `media_type`, `size`, `pages`, `parse_status` (queued, parsing, parsed, requires_review, failed), `review_status` (clear, quarantined, released, rejected), `quarantine_reasons`, `parser` (name, versions, settings, warnings, counts), `job_id`, `uploaded_by`, `created_at`, `deleted_at`; unique (`document_id`, `number`) |
| `blocks` | `id`, `tenant_id`, `project_id`, `document_version_id`, `position`, `kind` (heading, paragraph, list_item, table, cell, image), `text`, `page`, `path`, `level`, `start`, `end`, `flags` (for example `ocr`, `from_figure`, `tracked_change`); unique (`document_version_id`, `position`) |

- The **version text** is the blocks joined by a blank line; every block's text equals the
  version text at its offsets (R3a.2). Later proof spans point at these offsets.
- Parser details (Docling, OCR and model versions, settings, warnings) are stored on the
  version (`parser`), as the plan says. In V3a each version is parsed once; "parse again"
  arrives with V3b's run records.

### P4: Reading (R3a.2)

- **Docling** for PDF, DOCX, XLSX and MD, run locally: models are **built into the image**,
  downloads and remote services are **off** at run time, so documents never leave the
  installation.
- **DOCX:** before Docling, code makes a temporary copy with **every tracked change
  accepted** (setting `TZ_PARSE_TRACKED_CHANGES`: `accept` or `reject`); the stored file
  is never changed. After Docling, **tables inside table cells** are read from the Word XML,
  at any depth, and added to their cell. Both give counts and warnings.
- **Text-kept check:** the words of the file are compared with the words of the blocks;
  below `TZ_PARSE_TEXT_KEPT_MIN` (0.98) the version gets the warning `parser_text_lost`
  with the missing passages. This is how "no section is lost" is checked for every file.
- **OCR:** Tesseract through Docling, only for pages with no usable text layer; OCR blocks
  get the `ocr` flag. Languages from `TZ_PARSE_OCR_LANGUAGES` (default `eng`); adding a
  language means adding its Tesseract pack to the image.
- **Text in figures** (diagram labels) is kept as blocks with the `from_figure` flag.
- Docling's own output shape is never used after parsing: it is converted to our blocks.

### P5: The parse job

- Upload → file stored → version row (`queued`) → a job on the `documents` queue →
  progress over SSE (the V0 job system).
- The documents worker runs **one document at a time**, is restarted after 20 documents,
  stops a document after `TZ_PARSE_TIME_LIMIT_SECONDS` (900) and has a memory limit in
  Compose (6 GB). A failure sets `parse_status = failed` with the reason; the upload can be
  retried.
- **Smaller image:** the parse image installs the **CPU-only build of PyTorch** (a package
  index setting in `pyproject.toml`; no new package). Expected size: about 3 GB instead of
  10.7 GB.

### P6: Quarantine (R3a.4; 0003 M6)

- After parsing, `quarantine_reasons` (V2) runs on the version text. A secret sets
  `review_status = quarantined` with the reasons (counts only, never the values).
- Quarantine is **per version**: a secret in version 3 does not hide versions 1 and 2.
- A quarantined version is shown with a warning, and **no AI step reads it** (from V3b on).
- A BA (`manage_requirements`) **releases** it (AI steps then use the masked text only,
  as every AI call is masked) or **rejects** it (it stays visible as rejected; the file is
  never deleted). Routes: `POST /document-versions/{id}/release` and `/reject`.

### P7: The AI structure check moves to V3b (R3a.3)

The plan puts the AI heading check (R3a.3) in V3a, but also says the agent run records,
routing rules and prompt-injection safety must be in place **before the first AI call on
real text** (R3b.4, built in V3b). So the structure check is built in V3b, right after the
run records. In V3a, headings come from the parser only, and the text-kept check and
warnings show where a person should look.

### P8: Tests

- **Pure rules** (upload decisions, title stems, blocks and offsets, type checks, ZIP
  limits, the text-kept measure, TXT and CSV readers): ordinary unit tests, in CI.
- **Docling readers:** golden-file tests with small **made-up** documents in
  `tests/fixtures/documents/` (a DOCX with a nested table and a tracked change, a scanned
  PDF page, a TXT with underlined headings, an XLSX, a CSV, an MD), each with its expected
  blocks as JSON. They need the parse image, so they carry the marker `parse` and run in
  `tzv3-worker-documents`, like the live tests. No customer document is committed (0002).
- **Routes and screens:** API tests with the fake stores; web tests for each screen.

## Points confirmed by the user (2026-12-12)

1. **XLS and DOC are not accepted** in V3a (no approved reader); the dialog asks for XLSX or
   DOCX instead (P2).
2. **Limits:** 50 MB per file and 50 pages of OCR per file (P2).
3. **The AI structure check moves to V3b** (P7).
4. **Quarantine is per version**, not per document (P6).
5. **Deleting the newest version hides it** and keeps the file for audit (P1).
6. **CPU-only PyTorch and models built into the image** (P5, P4).
7. **The exit gate uses the one BRS** you uploaded plus the made-up test files, until more
   reference documents exist. The plan asks for five.

## Consequences

- Every later stage quotes blocks by version, block and offsets; the text-kept check
  protects them.
- A new file type later needs a reader and a new decision.
- A Docling upgrade changes `parser` versions on new parses only; old versions keep theirs.
