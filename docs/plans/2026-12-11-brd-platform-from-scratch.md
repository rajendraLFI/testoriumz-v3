# BRD-to-Defect Platform: Development From Scratch

**Date:** 2026-12-11. **Status:** blueprint for review.

**What this is:** the complete build guide for creating the platform from zero. It covers
architecture, foundations, the data model, and 14 delivery stages, each with its goal, build
tasks, APIs, screens, tests, deliverables and an exit gate.

**What it builds:** the 22-phase flow. A customer document goes in. It produces approved
requirements, use cases, acceptance criteria, test cases and test data; the tests run on a
schedule; failures become defects; reports and gap analysis come out. Every item traces back
to the sentence that caused it.

**Related documents:**
- The phase model page: https://claude.ai/artifact/DpUiy9Lh6wjUM8HPHbg896.
- `TZ V3/qa-agentic-qa-requirements-discovery-spec.md` (target spec).
- The TZV3 Jira backlog document (business requirements).
- The existing code in this repo (`python/ai-service`, `artifacts/api-server`) is a
  **reference implementation**. Its 77 decision records (`python/ai-service/docs/decisions/`)
  explain choices that are worth copying. Read them before designing the same stage again.

---

## Part 1: Foundations

### 1.1 The seven rules (every stage obeys them)

1. **Proof for everything.** Every fact, requirement, use case, criterion and test points to
   exact text: document, version, block and character range. With no proof it is not shown
   as "stated".
2. **The AI suggests, code checks, a person decides.** The model never writes to the source
   of truth without a code check. Meaning-changing steps need human approval.
3. **Understand first, extract second.** Build a whole-document map before extracting items.
4. **Nothing is silently dropped, merged or changed.** There is always a reason, an undo and
   an audit row.
5. **Quality ≠ confidence.** "Is the requirement clear?" and "did we extract it right?" are
   separate scores.
6. **Versioned and repeatable.** Same input plus same config gives the same output. A new
   document version shows only the differences.
7. **Measured.** An evaluation harness scores accuracy, and no stage ships if it makes the
   score worse.

### 1.2 Architecture

```
                    ┌────────────────────── Browser ───────────────────────┐
                    │  React 19 + Vite + TanStack Query + Tailwind/Radix    │
                    └───────────────▲───────────────────────────────────────┘
                                    │ HTTPS (JSON, SSE)
 ┌──────────────────────────────────┴────────────────────────────────────────────┐
 │ NODE PLATFORM  (Express 5, TypeScript)                                       │
 │  auth & roles · projects · environments · Test Lab · runs · defects ·        │
 │  reports · gap analysis · exports · notifications · /v2 proxy to AI service  │
 │  Playwright runner workers · scheduler · Drizzle → Postgres (platform DB)    │
 └───────┬───────────────────────────────▲────────────────────────▲─────────────┘
         │ signed HMAC requests           │ pull approved tests     │ artifacts
         ▼                                │ (Node pulls, never push)│
 ┌───────────────────────────────────────┴──────────────┐   ┌──────┴───────────┐
 │ AI SERVICE  (Python 3.14, FastAPI)                   │   │ Object storage   │
 │  documents · understanding pipeline · requirements · │──▶│ S3 / MinIO /     │
 │  use cases · criteria · test design · governance     │   │ SeaweedFS        │
 │  Celery workers ── Redis                             │   └──────────────────┘
 │  SQLAlchemy → Postgres + pgvector (AI DB)            │
 │  LLM layer → Gemini (generate + embed)               │
 └──────────────────────────────────────────────────────┘
```

**Why two services:**
- Python has the best parsing, OCR and AI libraries.
- Node has Playwright and the product UI.
- Each owns its own database. Only Node talks to the browser. Node calls Python with a
  signed header that carries tenant, project, user, role and capabilities.
- **Python never writes to Node's DB.** Node pulls approved items.

### 1.3 Tech stack

| Area | Choice |
|---|---|
| AI service | Python 3.14, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + Alembic, Celery + Redis, pytest (`asyncio_mode=auto`), uv, ruff, strict mypy |
| Parsing | Docling (DOCX/PDF), python-docx XML for nested tables and tracked changes, Tesseract OCR |
| AI models | Gemini: a fast model for most calls, a reasoning model for hard steps, a **different** model for validation, and an embedding model. All behind one provider interface |
| Vectors | pgvector in the AI DB |
| Platform | Node 22+, Express 5, TypeScript 5.9, Drizzle ORM + Postgres, Playwright, Vitest, pnpm workspaces |
| Frontend | React 19, Vite, wouter, TanStack Query, Radix + Tailwind |
| Contract | OpenAPI for Node routes → generated React Query hooks and Zod validators |
| Storage | S3-compatible (MinIO locally) |
| Optional | Neo4j graph mirror for impact queries (not needed for any stage below) |

### 1.4 Repositories and layout

```
platform/                         (pnpm monorepo)
  artifacts/api-server/src/
    routes/        auth, projects, environments, v2proxy, testlab, runs, defects, reports, gaps
    lib/           auth/, runs/, runner/, schedules/, defects/, reports/, exporters/, integrations/
  artifacts/web/src/              pages/, components/, hooks/
  lib/db/src/schema/              Drizzle tables;  lib/db/drizzle/  numbered SQL migrations
  lib/api-spec/openapi.yaml       contract;  lib/api-client-react, lib/api-zod (generated)

ai-service/
  src/ai_service/
    api/           deps.py (signed context), errors.py
    llm/           provider.py, cache.py, masking.py, redact.py, budget.py, language.py
    jobs/          celery_app.py, worker.py
    vocab/         loader + data/*.json (all content vocabularies)
    documents/     upload, versions, sets, roles, links
    understanding/ s01_parse … s09_publish, compare_versions
    requirements/  find, write, assemble, check, quality, questions, review
    use_cases/     candidates, write, links, check, review
    acceptance/    targets, write, check, review
    test_design/   ideas, cases, data_needs, gherkin, delivery
    governance/    approvals, waivers, comments, audit
    evaluation/    scorecard
  migrations/versions/            Alembic, numbered 0001…
  tests/                          unit (fake LLM) + tests/live (real DB)
  docs/decisions/                 one record per design decision (write before code)
```

### 1.5 Cross-cutting building blocks (built in Stage 0, used everywhere)

| Block | What it must do |
|---|---|
| **Tenancy** | Every row carries `tenant_id` + `project_id`. Every query is scoped, and a test proves one tenant cannot read another's rows. |
| **IDs** | UUIDv7 in Python. Integer serial IDs in Node. Human refs (`FT-012`, `UC3`, `UC3-AC2-TC1`) are separate columns. |
| **Auth and roles** | Node: login, sessions, users approved by an admin. Roles: admin, BA, tester, viewer. A capability matrix (view, manage_requirements, generate_plan, execute, edit_cases, manage_projects, manage_integrations…). The UI hides what the role can't do, and the API refuses it. |
| **Signed calls** | Node → Python: HMAC-SHA256 over method, path, timestamp, tenant, project, user, role, capabilities and the body hash. Python rejects a bad or stale (>5 min) signature. |
| **Run model** | Every long task is a **run row**: status queued, running, succeeded, failed or cancelled; progress `{step, done, total}`; tokens; cost; warnings. It streams over SSE. A crashed worker leaves the run failed, never stuck "running". |
| **LLM layer** | One `generate(model, system, prompt, schema, tenant)` returning parsed Pydantic plus usage. Temperature 0. JSON schema output. Retries with backoff. Rate limiter. Answer cache keyed by the request hash. Per-run token and cost budget. Prompt versions as constants. Data wrapped in `<data>` with escaping (prompt-injection guard). Masking wrapper (Stage 2). Fake provider for tests. |
| **Vocabularies** | All content lists (requirement kinds, claim types, section purposes, AC target types, test techniques) are **JSON config with a version**, loaded per project. Code holds no domain word lists. |
| **Proof spans** | `{document_version_id, block_id, start, end, quote}`. One code function `verify_quote(quote, block_text)` normalises whitespace, quotes and unicode, and requires an exact match. Everything uses it. |
| **Review model** | Every reviewable item has a status (`draft`, `needs_clarification`, `approved`, `rejected`) and `needs_re_review`; a reviews table (who, action, when, note); and proposals for AI edits (pending, accepted, rejected). |
| **Audit** | Every state change writes an audit row. Export is hash-chained JSONL (Stage 12). |
| **Storage** | Original files, images, screenshots and videos go to object storage. The DB stores only keys. |
| **Observability** | Structured JSON logs with run_id and tenant. LLM call log with tokens and cost, **never prompt text**. Health endpoint. A failed job is recorded on its run row. |
| **Crash safety** | Background jobs are wrapped, so one failure never kills the server. Error-path writes are guarded individually. |

### 1.6 Core data model (both databases)

**AI database (Python):**

| Group | Tables (key columns) |
|---|---|
| Documents | `documents` (title, status), `document_versions` (number, sha256, file key, parser info), `document_roles` (role, suggested_by, confirmed_by), `document_links` (from, to, link_type, status) |
| Reading | `blocks` (version, kind heading/paragraph/table/cell/image, path, text, page, position), `chunks` (blocks, text, token count), `chunk_vectors` (pgvector), `embedding_cache` |
| Understanding | `profile_claims` (claim_type, subject_block, claim_data, verification_status), `registry_entries` (names, actors, systems, ID families), `context_packs` |
| Facts | `facts` (kind, literal, normalised, labels, confidence, section_purpose), `fact_proofs` (span), `canonical_items` (merged facts), `merge_links` (undoable), `contradictions` (status, decided_by) |
| Links | `relations` (from, to, type, proof), `state_machines`, `workflows` |
| Validation | `validation_findings` (fact, verdict, model, note), `review_queue` |
| Package | `packages` (version, kind facts/full, frozen JSON key, readiness) |
| Change | `version_comparisons`, `version_changes`, `impact_records` (status, severity, advice) |
| Requirements | `requirement_runs`, `requirement_sets` (readiness), `requirements` (ref, doc_id, statement, kind, subtypes, category, status, needs_re_review, open_questions), `requirement_proofs`, `requirement_checks` (check_name, passed), `requirement_answers` (question_key, answer, by, on) |
| Use cases | `use_case_sets`, `use_cases` (ref, title, actor, preconditions, status), `use_case_steps` (flow main/alt/exception, position, text), `use_case_requirements`, `use_case_proofs` |
| Criteria | `ac_sets`, `ac_targets` (kind, basis), `acceptance_criteria` (ref, given/when/then, type, status), `ac_requirements` (many-to-many), `ac_proofs` |
| Test design | `tc_sets`, `tc_ideas` (technique, key, label, selection proposed/selected/declined), `test_cases` (ref, title, preconditions, expected, case_kind, status), `tc_steps` (position, actor, action, expected), `tc_data_needs` (name, kind fake/value/real, value), `tc_deliveries` (node_case_id) |
| Governance | `approvals` (item_kind, item_id, user), `waivers` (item, finding, reason, expires_on, revoked), `comments`, `assignments`, `audit_log` |
| Evaluation | `eval_runs` (manifest, metrics JSON, baseline diff) |

**Platform database (Node):**

| Group | Tables (key columns) |
|---|---|
| Identity | `users` (role, status pending/active), `sessions`, `project_members` |
| Projects | `projects` (name, test_config JSON), `environments` (name, base_url, credentials encrypted) |
| Tests | `test_plans`, `test_cases` (external_key, external_updated_at, ref, steps JSON, script JSON, status, enabled, disabled_reason, bindings JSON, source) |
| Data | `test_data_sets` (case, name, source auto/excel/csv/db, rows, status draft/approved) |
| Test Lab | `test_folders`, `test_folder_cases`, `test_schedules` (rule, time zone, environment, approved_by, approved_at, approved_config_hash, next_run_at, teams_connection) |
| Runs | `test_runs` (status, counts, schedule_id, started_by), `test_results` (case, status, reason, step results JSON), `evidence` (screenshot/video/log keys) |
| Healing | `heal_proposals` (case, run, base_hash, proposed_script, diff, status), `healing_memory` |
| Defects | `defects` (case, run, title, status draft/open/triaged/fixed/wont_fix/dismissed, flaky, jira_key, created_via) |
| Integrations | `jira_configs`, `teams_connections` |

---

## Part 2: Delivery stages

Each stage lists **Goal**, **Phases**, **Build tasks**, **APIs**, **Screens**, **Tests**,
**Deliverables** and an **Exit gate**. Effort assumes the team in Part 3.

### Stage 0: Foundations (4 weeks)

**Goal:** both services run, talk securely, and give every later stage its building blocks.

**Build tasks:**
1. **Repos and tooling.**
   - pnpm monorepo and Python uv project.
   - Lint, format and typecheck in CI (ruff, mypy strict, tsc).
   - Unit tests in CI. Docker Compose for local Postgres, Redis, MinIO and the two services.
2. **Node identity.**
   - Register (pending) → admin approves → login.
   - Sessions in an httpOnly cookie.
   - Seed-admin CLI script (there is no default account).
   - Roles and capability matrix; a project membership check.
3. **Signed proxy.**
   - Node `/v2/projects/:id/*` → Python, with an HMAC header and an allowlist of forwarded
     paths.
   - Python dependency `get_context()` verifies the header and scopes the DB session.
4. **Run model + SSE** on both sides, and a Celery worker with `run_with_db()`.
5. **LLM layer.** Provider protocol, Gemini provider, cache, rate limiter, budget, escaping,
   and a fake provider for tests.
6. **Vocab loader.** `load_vocab(kind, project_id)` merges the core file, packs and
   project overrides.
7. **Object storage** client and the audit-row writer.
8. **Crash safety and logging.**

**APIs:** `POST /auth/register|login|logout`, `GET /me`, `POST /admin/users/:id/approve`,
`/projects` CRUD, `GET /v2/projects/:id/health`, `GET /jobs/:id/events` (SSE).

**Screens:** login, register, pending notice, admin users, projects list, an empty project
shell with the 7-module navigation (Dashboard, Requirements, Test Plan, Test Lab, Defects,
Reports, Gap Analysis).

**Tests:**
- Tenant isolation.
- Bad, stale and missing signatures are refused.
- Each role sees and does only what it should.
- A crashed job ends `failed`.
- LLM retries and budget stop.

**Deliverables:** running stack via `docker compose up`, a CI pipeline, a seed-admin script,
an architecture README, and decision records for auth, IDs, the LLM layer and storage.

**Exit gate:** a signed round trip works (UI → Node → Python → back), and CI is green.

---

### Stage 1: Evaluation harness (2 weeks; in parallel with Stage 2)

**Goal:** be able to measure accuracy before building the AI parts (phase 22).

**Build tasks:**
1. **Reference set format** (CSV): ref, doc_id, quote, page, item_type, parent_ref, scope,
   obligation, notes. Write a guide for testers.
2. **Testers annotate 5 real BRDs.** One must have an annexure, and one must have an older
   version. A second tester reviews each.
3. **`evaluation/scorecard`:** match expected items to produced items by doc_id, otherwise by
   normalised quote. Report recall, precision, type accuracy, parent accuracy, scope
   accuracy, unsupported share and run time. Later extended to use cases, criteria and tests.
4. **Baseline file** and a **regression gate**: exit 1 when a metric drops by more than the
   tolerance. It runs in a nightly job against the 5 documents.

**Deliverables:** 5 reference sets, the scorecard CLI, the nightly job, and decision record
"targets and tolerance" (proposed: recall ≥ 0.90, precision ≥ 0.85, proof correct ≥ 0.98,
invented-as-stated = 0).

**Exit gate:** the scorecard runs on a hand-made export and catches a deliberate deletion.

---

### Stage 2: Intake, reading and privacy (5 weeks): phases 1–2

**Goal:** any customer file becomes clean, positioned, masked text, grouped into a confirmed
document set.

**Build tasks:**
1. **Upload and versions.**
   - sha256 fingerprint. An identical file gives "already uploaded".
   - The same title plus new content gives a new version.
   - Older versions are kept. A version can be deleted only if it is the newest one.
2. **Parsers.**
   - DOCX: headings, lists, tables including nested ones (read from the XML), images and
     their captions. Tracked changes are accepted, with a log.
   - PDF: text layer, with OCR (Tesseract) for scanned pages up to a page limit. Above the
     limit, the result is partial and marked `requires_review`.
   - TXT/MD: underline headings and numbering.
   - Output is **blocks** with page, path (heading chain) and character positions.
3. **Structure check.** The AI reviews the heading tree for missing or wrong headings. Code
   applies only safe fixes (level changes, splitting merged headings), and everything else
   becomes a warning.
4. **Privacy mask.**
   - Format rules: email, phone, Luhn-valid card, IBAN, and `password/secret/key/token: value`.
   - Stable placeholders: a salted hash of the value, so the cache still works.
   - Masking wraps **both** `generate` and `embed`. Answers are unmasked before any code
     check. Only counts are logged. A project switch turns it on.
5. **Document set and roles.**
   - The AI suggests each file's role (BRD, annexure, API spec, policy, notes, clarification)
     and links (annex_of, supersedes, duplicate_of, answers) with a reason.
   - Code verifies: supersedes needs a matching title stem and a later date or version;
     duplicate needs the same hash or similar text; annex needs to be cited by the target.
   - A person confirms or rejects in a table. Only confirmed links are used later.

**APIs:**
- `POST /projects/{p}/documents` (multipart)
- `GET /projects/{p}/documents`
- `GET /document-versions/{v}/blocks`
- `GET /projects/{p}/document-set`
- `POST /document-roles/{id}/confirm`
- `POST /document-links/{id}/confirm|reject`

**Screens:** the Requirements module → Documents tab: upload, version list, a reading view
(blocks with page numbers, warnings) and the role/link table.

**Tests:**
- Golden-file parser tests (DOCX with nested tables and tracked changes, scanned PDF,
  TXT).
- Masker unit tests: business values untouched, round trip restores the originals.
- Role verification table tests.
- Duplicate upload, and new-version rules.

**Deliverables:** parser module, masking module, document-set module, decision records
(parser choice, block granularity, OCR limit, masking, roles and links), and the Documents
UI.

**Exit gate:** the 5 reference BRDs parse with no lost sections (checked by testers against
the originals), and a prompt captured with masking on contains no seeded secret.

---

### Stage 3: Understanding (4 weeks): phases 3–4

**Goal:** understand the whole document set before extracting anything.

**Build tasks:**
1. **Chunking.** Structure-aware: a section stays with its subsections up to a size limit,
   and a requirement stays with its criteria; there are no title-only chunks. Embeddings go
   through a cache keyed by the text hash.
2. **Global map** (the AI over a document outline plus samples, verified by code):
   - **Profile claims**: document purpose, actors, systems, ID families and their patterns,
     numbering style, glossary terms, workflows and states.
   - **Registry**: canonical names with aliases.
   - **Context pack** per chunk: the relevant actors, terms and IDs.
   - Code verifies each claim: an ID pattern must match real IDs in the text, an actor must
     appear in a block, and so on. Rejected claims are kept with the reason.
3. **Section purpose.**
   - One claim per heading block: requirement, business_context, rule, data, security,
     example, future_scope, glossary, boilerplate or reference, with a reason. The list is a
     vocab file.
   - **Every section is still extracted.** The purpose label travels with its facts.
4. **Contradictions and open questions found at map level** are stored for review.

**APIs:**
- `POST /document-versions/{v}/understanding-runs`
- `GET /understanding-runs/{id}`
- `GET /document-versions/{v}/profile`
- `GET /document-versions/{v}/section-purposes`

**Screens:** Document tab → **Context map**: actors, systems, terms, workflows, and a section
list with purpose chips and reasons. Spot-check actions: confirm or change a purpose.

**Tests:**
- Claim verification (an ID pattern that matches nothing is rejected).
- Chunker invariants (no orphan titles; criteria stay with their requirement).
- Purpose labels attached to blocks.
- Scorecard: scope accuracy recorded.

**Deliverables:** chunk/embed module, global-map module, section-purpose claims, vocab files,
the Context map UI, decision records.

**Exit gate:** on the 5 BRDs every section has a purpose with a reason, and testers agree
with at least 90% of them.

---

### Stage 4: Extraction, reconcile, validation, package (6 weeks): phases 5–7, 20 (detection)

**Goal:** a verified, versioned "understanding package" of facts with proof.

**Build tasks:**
1. **Fact extraction** per chunk with its context pack.
   - The answer schema: kind (vocab), literal quote, normalised form, the document's own ID,
     values with units, labels and confidence.
   - **Code checks:**
     - `verify_quote`;
     - every number and unit in the normalised form exists in the quote;
     - IDs match the ID-family patterns.
   - Failures get one repair round (bounded), then the fact is dropped **with a logged
     reason**.
2. **Reconcile.**
   - Candidates come from embedding neighbours plus same-ID plus same-base-form matches.
   - The AI proposes: same / refines / conflicts / unrelated. Code requires matching values
     before allowing "same".
   - A **merge keeps every proof and can be undone**. A **conflict never merges**: it
     becomes a contradiction for a person.
   - Across documents, only through **confirmed** links. A superseded version is excluded.
3. **Relations and reasoning.** depends_on, triggers, refines, constrains; state machines
   only from stated transitions (no invention); workflows.
4. **Independent validation** with a **different model**. Each fact is re-judged against its
   proof:
   - verdicts supported, partly or unsupported;
   - a completeness check lists statements in high-value sections with no fact, then repairs
     them within a cap;
   - unsupported items and repairs go to the review queue.
5. **Publish.**
   - A frozen package (JSON in storage plus rows), with readiness: ready,
     ready_with_review_items, requires_review or failed.
   - **Fast path:** a facts package is published first, and the full package (links,
     reasoning) replaces it later.
6. **Compare versions.**
   - Block lineage across versions.
   - Fact changes: added, changed or removed, with severity.
   - The impact walk sets advice (keep, review, regenerate) for downstream items.

**APIs:**
- `GET /packages/{id}`
- `GET /packages/{id}/facts?kind=`
- `GET /contradictions`, `POST /contradictions/{id}/decide`
- `GET /review-queue`
- `POST /merges/{id}/undo`
- `GET /version-comparisons/{id}`

**Screens:**
- Facts view with proof highlight (click a fact and the source text lights up).
- Contradictions inbox.
- Review queue.
- "What changed" view between versions.

**Tests:**
- `verify_quote` property tests.
- Number and unit checks.
- Merge/undo round trip.
- A conflict is never merged.
- Cross-document only via confirmed links.
- Validation uses a different model id.
- Package determinism (same input → same package hash with cache on).
- Comparison on a seeded change.

**Deliverables:** extraction, reconcile, relations, validation, publish and compare modules;
decision records (fact contract, merge rules, contradictions decided by humans, validator
verdicts, readiness, fast path, impact rules); the UIs above.

**Exit gate:** on the scorecard, fact recall ≥ target and proof correct ≥ 0.98; the change
test flags exactly the seeded changes.

---

### Stage 5: Requirements and quality (5 weeks): phases 8–9

**Goal:** approved, clear requirements, with questions for the customer instead of guesses.

**Build tasks:**
1. **Find.**
   - Group package facts into requirement candidates, with a category: listed, part_of,
     extra_stated, extra_inferred, out_of_scope or not_a_requirement.
   - `future_scope` and `example` purposes **suggest** a category, with the reason shown.
2. **Write.**
   - Business-language statement; the customer's ID and wording kept; kind and subtypes
     from the vocab (multi-label); sub-items; references.
   - Inferred extras are clearly marked "inferred", with their basis.
3. **Assemble.** Link, merge, nest and number. Keep the document's numbering when it exists.
4. **Checks.**
   - Code set-checks: every listed item covered, no orphan sub-items, numbering unique, and
     so on.
   - An independent model gives verdicts: faithful, atomic, testable, business_language,
     obligation_kept.
5. **Quality register.**
   - Findings come from the verdicts (`testable`, `atomic`, `business_language`), open
     questions and set checks, each with a severity.
   - **Quality score** is separate from the **confidence score**, which comes from
     `faithful` and `obligation_kept`.
6. **Question pack.**
   - Export the open questions (requirement, document ID, quote, question, missing info,
     blocking).
   - Import answers (XLSX), stored with who and when. The requirement is marked
     needs_re_review, and the answer is shown as proof.
   - Optionally, the answers arrive as a `clarification` document (Stage 2 role) and go
     through the pipeline.
7. **Review.**
   - Approve, reject, clarify or edit. An edit creates a new version. Bulk approve for
     low-risk items. Undo.
   - **Gate:** an unanswered blocking question blocks approval (waivers come in Stage 12).

**APIs:**
- `POST /document-versions/{v}/requirement-runs`
- `GET /requirement-sets/{id}`
- `GET /requirement-sets/{id}/quality`
- `GET /requirement-sets/{id}/question-pack`
- `POST /requirement-sets/{id}/question-answers`
- `POST /requirements/{id}/review`
- `GET /requirement-sets/{id}/export?format=json|csv|md`

**Screens:**
- Requirements tab: cards with category, kind, proof, quality and confidence chips, and
  findings.
- Filters, bulk actions, and the question pack download and upload.

**Tests:**
- Categories.
- Numbering kept.
- Each set check catches its seeded fault.
- Verdict → finding mapping.
- Score maths.
- A blocking question blocks approval.
- Answers import with an unknown key gives 422.
- Scorecard: requirement recall and precision.

**Deliverables:** requirements module, quality and questions, Requirements UI, XLSX
question-pack export, decision records.

**Exit gate:** scorecard requirement recall ≥ 0.90 and precision ≥ 0.85 on the 5 BRDs; a
tester completes a question round trip.

---

### Stage 6: Use cases (3 weeks): phase 10

**Goal:** real user journeys built from approved requirements.

**Build tasks:**
1. **Candidates, code first.** From the stated workflows (Stage 4) plus clusters of approved
   requirements that share an actor and goal. Every candidate has its basis.
2. **Write.** Title, actor, preconditions, trigger, main flow, alternative flows and
   exception flows. Each step must be supported by a linked requirement or fact. Steps
   without support are flagged.
3. **Links and coverage.** use_case ↔ requirements (many-to-many). The coverage report lists
   **requirements with no use case**.
4. **Independent check** (unsupported steps, missing exceptions for stated rules).
5. **Review.** As in Stage 5, plus "regenerate one use case". Only approved use cases flow on.

**APIs:**
- `POST /requirement-sets/{id}/use-case-runs`
- `GET /use-case-sets/{id}`
- `POST /use-cases/{id}/review`
- `GET /use-case-sets/{id}/coverage`

**Screens:** Use cases tab: a list, plus a detail view with flows and requirement links; the
coverage panel.

**Tests:**
- Every step has support or a flag.
- Uncovered requirements are listed.
- Only approved requirements are used (scope setting).
- Scorecard extension: use-case recall against the testers' expected journeys.

**Deliverables:** use-case module + UI, decision record.

**Exit gate:** on the 5 BRDs, at least 90% of approved requirements belong to a use case, or
are explained (for example, non-functional requirements).

---

### Stage 7: Acceptance criteria (3 weeks): phase 11

**Goal:** testable pass/fail criteria. The requirement type decides what must be covered.

**Build tasks:**
1. **Targets by code.** The vocab maps kind and subtype to required targets:
   - main → success;
   - business rule with a limit → at the limit, just above, just below;
   - authorization → wrong role refused;
   - exception flows → each exception;
   - data → validation;
   - audit → record written.
2. **Write.** Given/When/Then per target, using real values from the facts. Many-to-many
   links to requirements.
3. **Testability check.** A concrete observable outcome; no vague words (the independent
   verdict); values match the facts.
4. **Coverage.** Every target has a criterion or a reason, and every approved use case has
   criteria.
5. **Review.** As before.

**APIs:**
- `POST /use-case-sets/{id}/ac-runs`
- `GET /ac-sets/{id}`
- `GET /ac-sets/{id}/coverage`
- `POST /acceptance-criteria/{id}/review`

**Screens:** Criteria tab, grouped by use case, with a target checklist per requirement.

**Tests:**
- The target table per kind.
- Values come from facts.
- Coverage completeness.
- Only approved use cases are used.

**Deliverables:** acceptance module + UI, the target vocab, decision record.

**Exit gate:** 100% of mandatory targets covered or explained on the 5 BRDs.

---

### Stage 8: Test design (5 weeks): phases 12–14

**Goal:** a person picks test ideas; cases are written only for those ideas, with data needs
and Gherkin.

**Build tasks:**
1. **Ideas by code.**
   - Per criterion, techniques from the vocab: main, limit_at, limit_below, limit_above,
     other_actor, condition_not_met, …
   - Dropped ideas keep a reason (no whole number, over the cap).
   - **Pre-selection:** main is always selected, then others up to the cap per criterion;
     the rest are proposed.
2. **Selection step.** The run pauses at `awaiting_selection`. The person ticks or declines
   ideas (bulk), then Continue. Declined ideas show as "not covered by choice".
3. **Write cases.**
   - Title, preconditions, steps (actor, action, expected), expected result, case kind
     (automated or manual), and the ref `UC3-AC2-TC1`.
   - Steps use `{{data}}` placeholders.
4. **Data needs.** Per placeholder: kind `fake` (with a fake kind such as email or name),
   `value` (exact, from the facts, e.g. 50001) or `real` (a person must supply it, e.g. an
   existing account).
5. **Independent check and review** (no autopilot for test cases).
6. **Gherkin.**
   - Rendered **by code** from the stored cases: preconditions → Given, actions → When/And,
     expected → Then.
   - Tags `@UC3 @AC2 @TC1 @req-FT-012`.
   - Checked by its own structural checker. An invalid feature is never exported.
7. **Delivery contract.**
   - `GET /tc-sets/{id}/delivery` returns approved cases not needing re-review, plus
     `retired` tombstones.
   - Node records each delivery (`POST /tc-deliveries`).

**APIs:**
- `POST /ac-sets/{id}/tc-runs`
- `GET /tc-sets/{id}/ideas`
- `POST /tc-sets/{id}/ideas/selection`
- `POST /tc-runs/{id}/continue`
- `GET /tc-sets/{id}`
- `GET /tc-sets/{id}/gherkin`
- `GET /tc-sets/{id}/delivery`
- `POST /tc-deliveries`

**Screens:** Test design tab: the idea picker (grouped by criterion, risk chips, bulk), case
list and detail, data needs, Gherkin preview and download.

**Tests:**
- Pre-selection rules.
- Paused-run state machine.
- Only selected ideas are written.
- Data-need kinds.
- Gherkin render and checker cases.
- The delivery payload shape.

**Deliverables:** test-design module + UI, technique vocab, Gherkin exporter, delivery
contract document, decision records.

**Exit gate:** a tester can go from one approved use case to selected ideas, approved cases
and a valid `.feature` file.

---

### Stage 9: Execution platform (6 weeks): phases 13 (in Node), 14, 16

**Goal:** approved cases run in a real browser, with evidence, honest statuses and safe
healing.

**Build tasks:**
1. **Pull delivery into Node.**
   - The pure planner: insert / update / hold / retire / unchanged, keyed by `external_key`.
   - **Hold** = a case that was pulled before and is now absent (it needs re-review):
     disabled with `source_changed`.
   - Retire = tombstone. Cases land approved and enabled, with source `brd_v2`.
   - A "Send to Test Plan" button.
2. **Environments.** Base URL; credentials encrypted (AES-GCM with an env key); the login
   recipe (form, SSO note, stored session).
3. **Test data.**
   - Data needs become **draft data sets**: sources auto (faker with a per-run seed),
     excel, csv or db.
   - A person fills in the `real` values and approves. Data-driven rows are supported.
4. **Runner** (Playwright worker pool):
   - Steps run either from a structured script (actions such as navigate, click, fill,
     assert) or from plain-English steps through an AI step interpreter (capped
     sub-actions per step).
   - Evidence: a screenshot per step, a video and a log. Per-case and total-run timeouts.
     Cancellation.
5. **Binding status per step.**
   - `bound` (runnable), `needs_data` (an approved value is missing) or `unbound`
     (manual-only, or not doable by the runner).
   - A case with any unbound step is **blocked, never run, never passed**.
6. **Healing as proposals.**
   - On a selector failure, capture the accessibility tree, and the AI proposes a new
     selector.
   - The current run may continue, marked `auto_healed` (visible).
   - The stored test changes **only** when a person accepts the proposal (diff view, hash
     check against concurrent edits).
   - Healing memory is keyed consistently, so known fixes are reused.
7. **Results.** Status per case: passed, failed, blocked (with a reason) or auto_healed.
   Live progress over SSE.

**APIs:**
- `POST /v2/projects/:id/tc-sets/:setId/pull`
- `/environments` CRUD
- `/test-data-sets` CRUD + approve
- `POST /projects/:id/runs`
- `GET /runs/:id`, `GET /runs/:id/events`
- `GET /projects/:id/heal-proposals`, `POST /heal-proposals/:id/accept|reject`

**Screens:**
- Test Plan module: cases with binding chips.
- Test Data page.
- Run page: live steps, screenshots, video.
- Proposed-fixes panel.

**Tests:**
- Delivery planner table (including hold-when-absent).
- Binding rules.
- A blocked case is never passed.
- Fake values differ per run.
- Heal accept with a changed case → 409.
- Healing-memory lookup equals insert.
- An end-to-end run against a sample app in CI.

**Deliverables:** delivery puller, environments, test data, runner, bindings, heal proposals,
Test Plan / Data / Run UIs, decision records (delivery, bindings, heal mode).

**Exit gate:** cases from one BRD run against a sample app; the evidence is complete; a
broken selector produces a proposal, not a silent change.

---

### Stage 10: Test Lab (4 weeks): phase 15

**Goal:** organised, scheduled, **approved** test runs.

**Build tasks:**
1. **Folders (suites).** Nested, with cases in several folders. Run a folder.
2. **Schedules.**
   - Rules: once, daily or weekly, with a time zone. The next run is a pure function.
   - The scheduler tick claims due schedules with a conditional UPDATE, so two instances
     never double-run.
3. **Run-plan approval.**
   - A schedule names its environment.
   - An approval stores who, when and the config hash. Editing the folder, environment,
     rule or cases clears it.
   - The scheduler skips unapproved schedules (logged) and moves `next_run_at` forward.
4. **Notifications.** Teams/email reminders before a run, and a summary after it (pass,
   fail, blocked, link).
5. **Run comparison** by case: new failures, fixed, still failing.

**APIs:**
- `/projects/:id/test-lab/folders` CRUD
- `/schedules` CRUD
- `POST /schedules/:id/approve`
- `POST /folders/:id/run`
- `GET /runs/compare?a=&b=`

**Screens:** Test Lab: a folder tree, the schedule list with an approval state, a calendar of
the next runs, and run comparison.

**Tests:**
- next-run maths, including DST and time zones.
- Claim concurrency.
- An unapproved schedule never runs; an edit clears the approval.
- Notification payloads.

**Deliverables:** Test Lab module + UI, scheduler, notification sender, decision records.

**Exit gate:** an approved nightly schedule runs 3 nights in a row on its own; editing it
stops it until it is approved again.

---

### Stage 11: Defects, reports, traceability, gap analysis (5 weeks): phases 17–19

**Goal:** failures become trusted defects, and everyone sees coverage and gaps.

**Build tasks:**
1. **Draft defects.**
   - A failed case creates a **draft** with steps, evidence, the error and links to its
     requirement, use case and criterion.
   - One defect per case: a fixed defect reopens; a won't-fix defect stays closed.
   - Confirm → open, or dismiss. Assignment and status flow (open → triaged → fixed or
     won't fix).
2. **Flaky detection.** At least 2 flips in the last 5 results flags the case as flaky. A
   flaky draft is never auto-confirmed.
3. **Jira.** Project config, a push of **confirmed** defects (with a preview), and the
   issue key stored. Optional auto-push after confirmation.
4. **Traceability.**
   - A trace per requirement: requirement → use cases → criteria → tests → last result →
     defect. Each row shows `not_delivered`, `not_run`, `source_changed`, passed or failed.
   - A full matrix export (XLSX/DOCX).
5. **Reports.** The dashboard (live runs, pass rate, open defects) and reports: run summary,
   defect report, coverage report, trend. Exports in XLSX, DOCX and PDF (print view).
6. **Gap analysis.**
   - **BRD vs execution:** per requirement, not covered / not run / failing / passing.
   - **App vs BRD:** pages or screens found by an exploration crawl that no requirement
     mentions. This needs the optional crawler; otherwise, gaps come from test results only.

**APIs:**
- `/projects/:id/defects` (+ PATCH status)
- `POST /defects/:id/confirm|dismiss`
- `/jira/defects/preview|push`
- `GET /v2/projects/:id/requirements/:reqId/trace`
- `GET /reports/*`
- `GET /v2/projects/:id/gap/execution-vs-brd`

**Screens:** Defects (with a drafts filter and flaky badge), Reports, the Dashboard, the Gap
Analysis tab, and the Trace side panel on every requirement.

**Tests:**
- Draft/confirm/dismiss transitions.
- Jira skips drafts.
- The flaky window.
- Trace builder rows.
- Gap verdicts.
- Report export files open (XLSX/DOCX checks).

**Deliverables:** defects, Jira, reports, trace and gaps modules + UIs; decision records.

**Exit gate:** a tester follows one requirement from the BRD to its defect in Jira, through
the UI only.

---

### Stage 12: Governance and change management (4 weeks): phases 20–21

**Goal:** safe approvals, honest waivers, a full audit trail, and controlled change.

**Build tasks:**
1. **Two-person approval.**
   - For the kinds in a setting (default: security, compliance; optionally payments).
   - Two distinct approvers, neither of them the author.
   - The item shows "needs second approval".
2. **Waivers.**
   - Waive a finding or blocking question with a reason and an expiry date.
   - A daily job re-opens expired waivers (the item becomes needs_re_review and blocks
     again).
3. **Comments and assignment** on any item, with an "Assigned to me" view.
4. **Audit export.** Every review action, approval and waiver as JSONL, hash-chained and
   HMAC-signed, plus a verify tool.
5. **Change management, end to end.**
   - A new document version runs compare → impact advice → requirements, use cases,
     criteria and tests are marked needs_re_review (carry-over for unaffected items).
   - Node holds the affected executable cases.
   - The UI shows "what changed and what needs review" in one queue.
6. **Exports.** Chain XLSX/DOCX, `.feature` zip, and TestRail/qTest CSV adapters, each with
   provenance columns (document version, proof).

**APIs:**
- `/approvals`
- `/waivers` (+ revoke)
- `/comments`
- `/assignments`
- `GET /projects/{p}/audit.jsonl`
- `GET /projects/{p}/change-queue`
- `/exports/*`

**Screens:** the second-approval badge and flow, the waiver dialog (reason + date), the
comment thread, the assignments view, the change queue and the exports page.

**Tests:**
- The approval-state rules (the author is excluded).
- Waiver expiry inclusive of the end date.
- The expiry job.
- Audit chain tamper detection.
- Change test: one changed line flags only its chain.

**Deliverables:** governance module, change queue, export adapters, UIs, decision records.

**Exit gate:** an auditor-style walkthrough passes: who approved FT-012, based on which
version, and with which waivers.

---

### Stage 13: Hardening and release (4 weeks)

**Goal:** safe, fast and usable enough for customers.

**Build tasks:**
1. **Safety test suite.**
   - Prompt injection inside documents ("ignore previous instructions…") changes nothing.
   - Tenant isolation fuzzing.
   - No secrets in logs.
   - SSRF guard on target URLs (block link-local and metadata addresses; optionally private
     ranges).
   - The file-upload limits and type checks.
2. **Performance.**
   - A 50-page BRD facts package in under the agreed time (measure first; the reference
     implementation took about 53 minutes for the full package).
   - Parallel chunk calls, caching, fewer and bigger calls.
3. **Usability gate.**
   - A product owner approves a requirement and its criterion in under a minute.
   - A QA lead finds uncovered requirements and unbound steps without reading every case.
4. **Ops.**
   - Deploy scripts, backups, migrations on deploy, rollback to the previous build, and
     monitoring and alerts on failed runs.
5. **Documentation.** User guide per module, admin guide, API reference, runbook.

**Deliverables:** safety and performance reports, a usability study note, ops scripts, docs,
and release notes.

**Exit gate:** all quality gates green for 2 consecutive weeks, and sign-off from the product
owner and the QA lead.

---

## Part 3: Team, timeline and gates

### 3.1 Team

| Role | Count | Main stages |
|---|---|---|
| Tech lead / architect | 1 | all; decision records |
| Python / AI engineers | 2 | 1–8, 12 |
| Node / backend engineers | 2 | 0, 9–12 |
| Frontend engineer | 1 | screens for every stage |
| QA / testers (also annotate references) | 2 | 1 (references), test every stage |
| Product owner / BA | 1 (part-time) | approvals, question rounds, acceptance |
| DevOps | 0.5 | 0, 13 |

### 3.2 Timeline (about 12 months)

| Months | Python track | Node / UI track | Testers |
|---|---|---|---|
| 1 | Stage 0 | Stage 0 | Pick 5 BRDs |
| 2 | Stage 2 (intake, reading, privacy) | Stage 0 UI, module shell | Stage 1 reference sets |
| 3 | Stage 3 (understanding) | Documents and Context map UI | Score Stage 2–3 |
| 4–5 | Stage 4 (extraction, package) | Facts, contradictions and review UIs; Stage 9 groundwork (environments, runner) | Score Stage 4 |
| 6 | Stage 5 (requirements, quality) | Requirements UI; runner continued | Question round trip |
| 7 | Stages 6–7 (use cases, criteria) | Use case and criteria UIs; Stage 9 delivery and data | Test 6–7 |
| 8 | Stage 8 (test design) | Stage 9 bindings and healing | Test 8–9 |
| 9 | Change support | Stage 10 (Test Lab) | Test 10 |
| 10 | Exports | Stage 11 (defects, reports, gaps) | Test 11 |
| 11 | Stage 12 (governance, change) | Stage 12 UIs | Test 12 |
| 12 | Stage 13 | Stage 13 | Release testing |

**Testers get something to test every month from month 2 onward.**

### 3.3 Quality gates (checked at every exit)

| Gate | Rule |
|---|---|
| CI | lint, types and unit tests green; migrations apply to an empty DB |
| Scorecard | no tracked metric drops beyond the tolerance; targets met by the stage that owns them |
| Proof | 0 items shown as "stated" without verified proof |
| Safety | 0 secrets in prompts or logs (with masking on); injection suite passes (from Stage 4) |
| Honesty | 0 unbound or blocked cases reported as passed |
| Docs | every design choice in this stage has a decision record |

### 3.4 Main risks

| Risk | Mitigation |
|---|---|
| AI accuracy below target | Scorecard from month 2; prompt versions; bounded repair loops; a person reviews |
| Slow pipeline | Fast path, caching, fewer and bigger calls, and parallel chunks; time is measured from Stage 4 |
| AI cost | Per-run budgets, answer cache, and fast models by default |
| Customer data exposure | Masking (Stage 2), no prompt logging, tenant isolation tests |
| Review overload | Pre-selection, bulk approve for low risk, findings-first review |
| Flaky target apps | Flaky detection, draft defects, run comparison |
| Scope creep from the 100 spec questions | Answer only the questions for the current stage, in its decision record |

### 3.5 Deliverables checklist (per stage)

- [ ] Decision records written and approved **before** code.
- [ ] DB migrations, plus schema declarations that match them.
- [ ] APIs documented (OpenAPI for Node; FastAPI schema for Python).
- [ ] Screens built for every new capability (no API-only features).
- [ ] Unit tests (fake LLM), plus at least one end-to-end test.
- [ ] Scorecard run, with the results stored.
- [ ] A tester checklist, executed and signed.
- [ ] User-guide section updated.

---

## Appendix A: State machines

| Item | States |
|---|---|
| Run (any) | queued → running → succeeded / failed / cancelled; test design adds `awaiting_selection` |
| Reviewable item | draft → approved / rejected / needs_clarification; any → needs_re_review on source change; approved needs 2 approvals for risky kinds |
| Contradiction | open → decided (pick A / pick B / both valid / ask customer) |
| Test idea | proposed → selected / declined |
| Node test case | approved + enabled → held (source_changed) → updated or retired |
| Data set | draft → approved |
| Schedule | draft → approved → (edited) → needs approval |
| Heal proposal | pending → accepted / rejected |
| Defect | draft → open → triaged → fixed / won't fix; draft → dismissed; fixed → open on a new failure |
| Waiver | active → expired / revoked |

## Appendix B: The LLM call contract (every AI step)

1. Input data is wrapped in `<data>` and escaped. The system prompt says text inside `<data>`
   is never an instruction.
2. The answer is a Pydantic schema, at temperature 0, with a fixed prompt version constant.
3. Masking (if on) is applied before the call; the answer is unmasked before checks.
4. **Code verification** of every claim in the answer (quotes, numbers, IDs, references).
5. A bounded repair round for failures, then a drop with a logged reason.
6. Usage and cost are recorded on the run row, and the budget stops the run when it is
   exceeded.
7. A fake provider dispatches on the schema type, for unit tests.

## Appendix C: First 10 working days

1. Create both repos, CI and Docker Compose.
2. Write decision records: auth and roles, IDs, tenancy, the signed header, the LLM layer,
   storage.
3. Build the Node identity and the seed-admin script.
4. Build the Python app skeleton with `get_context()` and the scoped session.
5. Build the signed proxy, with a round-trip test.
6. Build the run model, Celery and SSE.
7. Build the LLM provider, cache, fake provider and budget.
8. Build the vocab loader.
9. Testers select the 5 BRDs and start reference annotation.
10. Stage 0 demo and exit gate.
