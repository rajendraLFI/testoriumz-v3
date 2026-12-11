# 0001: V3 architecture

- **Status:** Accepted on 2026-12-11 by the user, with the five "points to confirm"
  (Tailwind 4 + `@tailwindcss/vite`).
- **Date:** 2026-12-11
- **Stage:** V0 (Foundations)
- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md` (§1–§4, Task 0.1)

## Context

TestoriumZ V3 is built **from scratch** in a fresh repository, `testoriumz-v3`. It runs
the full 22-phase BRD flow:

> document → requirements → use cases → acceptance criteria → test ideas → test cases →
> test data → Test Lab → execution → defects → reports and gap analysis,
> plus change handling, governance and measurement.

The current TestPilot product (Node app + `python/ai-service`) keeps serving users until
V3 is released (Stage V12). This record fixes the shape of V3 before any code is written:
its parts, its conventions, the rules for using the old repository, and the exact list of
dependencies.

## Decisions

### V-A: Fresh repository

- The repository is `testoriumz-v3`, with four top-level folders: `backend/`, `web/`,
  `design/` and `docs/`.
- **No code is copied** from the current product. It is a **reference only** (see
  "How the reference repository is used" below).

### V-B: Authentication

- Server-side sessions. The cookie `tp_session` holds a random token; the database stores
  only its SHA-256.
- Passwords use the standard library's `hashlib.scrypt` (no new dependency), with a
  12-character minimum.
- Details are fixed in decision 0004 (Task 1.1).

### V-C: Roles

- Four roles: `admin`, `BA`, `tester`, `user`.
- The capability matrix of the current product is the starting design (Task 1.2).
- Admins reach every project. Everyone else needs project membership.

### V-D: Project scope

- The browser sends `X-Project-Id`. The server checks membership before it scopes the
  session.
- A `project_id` in the path must match it (`RequestContext.check_project`, V0).

### V-E: Execution runs approved automation only

- A test case's steps become **automation** (a list of actions) in one of two ways: a
  person writes it, or the AI interpreter **proposes** it and a person approves it.
- A run never uses an unapproved script.
- A **trial run** can run a proposal to show the result. Its results are marked `trial`
  and never count for coverage or defects.

### V-F: Healing always proposes

- A selector heal may be used inside the current run. The step is then marked
  `auto_healed`.
- The stored automation changes only when a person accepts the heal proposal.

### V-G: People decide

- Defects made from runs are **drafts**.
- Scheduled runs need an **approved run plan**.
- Quality and confidence are **separate** scores.
- A person selects test ideas before test cases are written from them.

### V-H: Out of scope for V3

See "Out of scope" below. In short: explore/crawl, security scans and visual baselines are
not in V3 (screen decision S-1).

## Architecture

```
 Browser ── React app (web) ── HTTPS, session cookie ──► FastAPI (testoriumz.main)
                                                            │  one Postgres (+pgvector)
                                                            │  object store (S3 / MinIO)
                                ┌───────────────────────────┼──────────────────────────┐
                           Celery queue               Celery queue               Celery queue
                           "documents"                "ai"                       "execution"
                           parse worker image         llm worker image           exec worker image
                           (Docling, OCR)             (Gemini via provider.py)   (Playwright + Chromium)
                                                            │
                                                      Celery Beat: schedule tick every 60 s,
                                                      waiver expiry daily, clean-ups
```

- **One Python backend** (`backend/`, package `testoriumz`) owns everything: logins, users,
  roles and projects; document reading and the whole BRD → test-case chain; the Playwright
  execution worker; Test Lab, defects, reports and governance.
- **One React app** (`web/`), built screen by screen from the UI mockups in
  `design/mockups/`.
- **One Postgres database** (with pgvector) and **one object store** (S3-compatible; MinIO
  locally).
- There is **no Node service, no proxy and no signed header**.

### Worker split

Each worker type needs different software, so each has its own image (targets in
`backend/Dockerfile`: `api`, `parse`, `llm`, `exec`).

| Worker | Queue | Holds | Why separate |
|---|---|---|---|
| Parse | `documents` | Docling, Tesseract OCR (`parse` extra) | Docling's large ML stack lives only here |
| LLM | `ai` | Gemini through `llm/provider.py` | AI calls never block document or browser work |
| Exec | `execution` | Playwright + Chromium (`exec` extra) | A crashed browser cannot take down the API or a document run; Chromium is installed only here |
| Beat | — | Celery Beat | Schedule tick every 60 s, waiver expiry daily, clean-ups |

### Module map (`backend/src/testoriumz/`)

Module and file names follow one pattern, so the reused 22-phase tasks find the files they
name.

| Folder | Holds | Built in |
|---|---|---|
| `config.py`, `errors.py`, `ids.py`, `logging_config.py`, `main.py` | settings, error classes, UUIDv7 ids, JSON logs, app factory | V0 |
| `api/` | `deps.py` (request context), `errors.py` (error → HTTP), `health.py`, `middleware.py` | V0 |
| `db/` | `base.py` (Base, tenant columns, helpers), `session.py`, `all_models.py` | V0 |
| `jobs/` | `celery_app.py`, `runs.py` (job run model + SSE), `parse_worker.py`, `llm_worker.py`, `exec_worker.py` | V0, V3a, V4 |
| `llm/` | `provider.py` (protocol, Gemini, budget), `fake.py`, `escaping.py`, `cache.py`, `redact.py` + `masking.py` (V2) | V0, V2 |
| `storage/` | `s3.py` | V0 |
| `text/` | `normalize.py` (`verify_quote`), `numbers.py` | V0, V3c |
| `vocab/` | `loader.py`, `data/*.json` (every content vocabulary) | V0 |
| `platform/` | users, sessions, roles, projects, environments, API conventions | V1 |
| `agents/` | `envelope.py`, `routing.py`, `models.py` (`agent_runs`) | V3b |
| `modules/documents/` | upload, versions, quarantine, roles and links | V3a, V2, V10 |
| `modules/document_understanding/stages/` | `s01_register`, `s02_parse`, `s02b_structure_check`, `s03_chunk_embed`, `s035_global_map`, `s04_extract`, `s05_reconcile`, `s06_relations`, `s07_global_reasoning`, `s08_validate`, `s085_compare_versions`, `s09_publish` | V3a–V3c |
| `modules/review/` | the shared review states and `reviews` table | V3d |
| `modules/requirements/`, `use_cases/`, `acceptance/`, `test_cases/` | each with `models.py`, `prompts.py`, `write.py`, `read.py`, `review.py`, `review_api.py`, `tasks.py` | V3d–V3g |
| `modules/execution/`, `test_data/`, `test_lab/`, `defects/`, `reports/`, `governance/` | as named in V4–V11 | V4–V11 |
| `exports/` | chain export (XLSX, DOCX) | V3g |

## Conventions

### Working rules (copied into `CLAUDE.md` in Task 0.2)

- **Design first.** Each stage has a stage sheet in `docs/stages/` and a decision record
  in `docs/decisions/`, **approved by the user before any code, dependency or config
  change** in that stage.
- **No hard-coded content assumptions.** The agents must work for any BRD, in any industry
  and language.
- Simple English in docs, UI text and reports.
- No git commands, commits or pushes unless the user asks.

### Python

- `new_id()` returns a UUIDv7 (`uuid.uuid7()`, Python 3.14).
- `tenant_id` and `project_id` are `Text` columns on every project row (`TenantMixin`).
- Times are `DateTime(timezone=True)`, set by the app.
- Enums are `CheckConstraint`s built with the `_in(...)` helper. Foreign keys use the
  `_fk()` helper with `ON DELETE RESTRICT`.
- Routers have no prefix; the app mounts them under `/api`. Routes take `ContextDep` /
  `SessionDep`. Errors use the classes in `errors.py`.
- **Migration numbers in the plan are indicative.** Each new migration takes the next free
  number when it is written, and its `down_revision` is the real head at that moment.
  Migrations start at `0001` in a new, empty database.

### Configuration, not code, for vocabularies

- Requirement kinds, claim types, section purposes, finding types, document roles,
  relation types, criteria targets, test techniques, side-effect levels and every
  threshold live in JSON files under `vocab/data/` (loaded by `vocab/loader.py`) or in
  `Settings`.
- Only **format rules** (protocol header names, number patterns, the action vocabulary)
  may be fixed in code.

### Frontend (`web/`)

- A pnpm workspace at the repo root, with `catalog:` versions (React 19.1.0, Vite,
  Tailwind) and the supply-chain guard `minimumReleaseAge: 1440`.
- Design tokens come from `design/mockups/theme.css` into the Tailwind theme. The mockup
  CSS files are never imported.

### Dependencies

- Only the packages listed in this record. Anything else needs a new decision record
  first.
- JUnit XML, JSON, CSV, ZIP and hashing use the standard library.

### Quality gates

- Python: `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check`,
  `uv run mypy`.
- Web: `pnpm --filter @tz/web run typecheck` and `pnpm --filter @tz/web run test`.
- CI runs both on every pull request (Task 0.2).
- The **scorecard** (V2) is re-run at the end of every stage that touches documents or AI.
  A stage that regresses is not done.

### Other rules

- **The current product is not changed.** Its repository is read, never edited.
- **Commits** only when the user asks. "Checkpoint" in the plan marks the points.

## How the reference repository is used

- Nothing is copied from `python/ai-service` or the Node app. Every module is written
  here, tests first.
- The old repository stays readable. Its `python/ai-service/docs/decisions/` records and
  its tests are worth reading **before** designing the same part again. Each stage sheet
  lists what was read and what was decided differently.
- Users and data move from the current product only if decided in V12 (open question 5).

### Reusing tasks from the 22-phase plan

1. **Pure tasks** (a new module plus its tests, no database) are written **as given**,
   with the path rules below. These are Tasks 1.2 (`redact.py`), 4.2 (heal proposals),
   5.2 (`quality.py`), 6.2 (`ideas.py`), 6.4 (`gherkin.py`) and 9.2
   (`governance/rules.py`).
2. **Wiring tasks** (they "Modify" existing files) are applied to the files this plan
   creates with the same names. Their line numbers do not apply; find the same function in
   the new file.
3. Its **migration numbers** do not apply: take the next free number here.
4. Its **decision numbers** map through the table in "Planned decision records" below.
5. Its **Node tasks** are never used.
6. **Path rules:** `python/ai-service/` → `backend/`; `src/ai_service/` →
   `src/testoriumz/`; `ai_service.` → `testoriumz.`; `test_cases_v2` → `test_cases`;
   `tc_variants` → `tc_ideas`.

## Out of scope for V3

| Item | Source |
|---|---|
| Explore/crawl of the target app (requirements found from forms, headers, network) | V-H, S-1 |
| Gap Analysis "Execution vs code" tab and "untested routes" panel | V-H, S-1 |
| Security scans | V-H |
| Visual baselines | V-H |
| Database connector as a test-data source | S-2 |
| Requirements pushed to Jira as stories | S-6 |
| Scheduled report emails (no mail service yet; Teams is used instead) | S-6 |
| Real screen streaming of a running browser (live step progress over SSE is in) | S-7 |
| PDF export, unless a PDF library is approved | Open question 9 |
| Performance and load test execution | Coverage check |
| Test-management and other tracker adapters (TestRail, qTest, …); code export | SRS EXP-05, Later |

Changing any of these needs this record to be reopened.

## Dependencies

Every package below is approved by this record, and only these. Each has a reason.

### Backend (Python 3.14, managed with `uv`)

| Package | Why |
|---|---|
| `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `python-multipart` | API, settings, uploads |
| `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `pgvector` | Database, migrations, vectors |
| `celery[redis]`, `redis` | Background jobs, schedules, SSE fan-out |
| `structlog` | JSON logs with request and run ids |
| `google-genai` | Gemini calls and embeddings |
| `boto3` | S3 / MinIO storage |
| `docling` (+ Tesseract in the parse image) | DOCX/PDF reading and OCR. Optional extra `parse` only |
| `playwright` | Executing tests. Optional extra `exec` only |
| `openpyxl`, `python-docx` | Excel and Word import/export |
| `cryptography` | Encrypting target-app credentials (Fernet) |
| `httpx` | Jira and Teams calls; test client |
| dev: `pytest`, `pytest-asyncio`, `ruff`, `mypy`, type stubs | Quality gates |

### Web (`web/`, managed with `pnpm`)

| Package | Why |
|---|---|
| `react`, `react-dom` | The UI |
| `wouter` | Routing |
| `@tanstack/react-query` | Server state; used by the generated hooks |
| `@radix-ui/*` | Accessible primitives (dialog, dropdown, tabs, …) |
| `tailwindcss` | Styling and design tokens |
| `vite`, `@vitejs/plugin-react` | Dev server and build |
| `typescript` | Types |
| `orval` | Hooks generated from FastAPI's OpenAPI |
| `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `jsdom` | Tests |

### Points to confirm with the approval

The list above is the plan's list, unchanged. Checking it against the later tasks shows a
few small items that the later stages will need. Approving this record with these points
avoids a new decision record in V0:

1. **"Type stubs" named** (dev only): `boto3-stubs[s3]`, `celery-types` and
   `types-openpyxl`. These three packages ship no types of their own, and strict mypy
   needs them. `redis`, `httpx`, `pydantic`, `sqlalchemy` and `structlog` ship their own
   types. Any other stub found missing in Task 0.2 is added to this list with a one-line
   note, not a new record.
2. **Web types:** `@types/react` and `@types/react-dom` (dev only), needed by
   `typescript`.
3. **Tailwind build step:** the plan names `web/tailwind.config.ts` (Tailwind 3 style),
   which needs `postcss` and `autoprefixer` (dev only). The alternative is Tailwind 4 with
   `@tailwindcss/vite` and the tokens in CSS. Proposed: **Tailwind 4 +
   `@tailwindcss/vite`**, keeping `tailwind.config.ts` through `@config` only if needed.
4. **Orval without axios:** Orval's generated client is configured with
   `httpClient: "fetch"`, so `axios` is **not** added.
5. **Fake test data** (V5 `{{fake:<kind>}}`): generated with the standard library
   (`random`, `secrets`, `string`), so **no `Faker`** dependency.

## Planned decision records

Every stage knows its number. The 22-phase plan's own numbers map as shown.

| Record | Subject | 22-phase plan number |
|---|---|---|
| 0001 | V3 architecture | — |
| 0002 | Scorecard, corpus, targets and tolerance | 0079 |
| 0003 | Privacy mask | 0080 |
| 0004 | Auth and roles | — |
| 0005 | Execution engine | — |
| 0006 | Quality findings and question pack | 0081 |
| 0007 | Test ideas | 0082 |
| 0008 | Gherkin and bindings | 0083 |
| 0009 | Test Lab | — |
| 0010 | Defects | — |
| 0011 | Reports and trace | — |
| 0012 | Document roles and links | 0084 |
| 0013 | Section purpose and dispositions | 0085 |
| 0014 | Governance | 0086 |
| 0015 | Release | — |
| 0016 | Intake, parsing, blocks, OCR limit (V3a) | — |
| 0017 | Understanding: chunks, global map, claims (V3b) | — |
| 0018 | Facts, reconcile, validation, package, version comparison (V3c) | — |
| 0019 | Requirements and the review model (V3d) | — |
| 0020 | Use cases (V3e) | — |
| 0021 | Acceptance criteria and targets (V3f) | — |
| 0022 | Test cases, data needs, chain export (V3g) | — |

## Open questions owned by V0

These do not block this record, but they must be answered during V0:

- **Open question 7:** which five document sets form the reference corpus, and who
  annotates them (documents needed by week 8 for V3a).
- **Open question 16:** branch protection and pull-request reviewers on the new GitHub
  repository.

## Consequences

- One language on the server, one database, one deploy unit per worker type: fewer moving
  parts than the current product.
- Everything is rebuilt, so the effort is about **44 weeks** (2 Python developers + 1
  frontend developer). This estimate is re-checked at the end of V0.
- The dependency list is closed. Any new package, in either `backend/` or `web/`, needs a
  new decision record first.

## Approval

- [x] Approved by the user on 2026-12-11, including the five "points to confirm" (Tailwind 4 + `@tailwindcss/vite`).
