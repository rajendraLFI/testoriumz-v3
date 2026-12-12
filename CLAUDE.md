# TestoriumZ V3: working rules

TestoriumZ V3 turns business documents (BRDs) into requirements, use cases, acceptance
criteria, test cases and test data, runs the tests in a browser, and reports defects and
gaps. One Python backend (`backend/`, package `testoriumz`) and one React app (`web/`).

- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md`
- **Architecture and approved dependencies:** `docs/decisions/0001-v3-architecture.md`
- **UI mockups:** `design/mockups/` (content and flow, not the final look)

## Working rules

- **Design first.** Each stage has a stage sheet in `docs/stages/` and a decision record in
  `docs/decisions/`. The user approves both **before any code, dependency or config
  change** in that stage.
- **No hard-coded content assumptions.** The agents must work for any BRD, in any industry
  and language. Vocabularies (requirement kinds, claim types, section purposes, finding
  types, document roles, relation types, criteria targets, test techniques, side-effect
  levels) and every threshold live in `backend/src/testoriumz/vocab/data/*.json` or in
  `Settings`. Only format rules (protocol header names, number patterns, the action
  vocabulary) may be fixed in code.
- **Simple English** in docs, UI text and reports.
- **No git commands, commits or pushes** unless the user asks.
- **Dependencies:** only those approved in decision 0001. Anything else needs a new
  decision record first. JUnit XML, JSON, CSV, ZIP and hashing use the standard library.
- **Tests first.** Every new rule gets its tests before its code.
- **The current product (TestPilot) is a reference only.** Read it to learn; never copy its
  code and never edit its repository.

## Python conventions

- `new_id()` returns a UUIDv7 (`uuid.uuid7()`, Python 3.14).
- `tenant_id` and `project_id` are `Text` columns on every project row (`TenantMixin`).
- Times are `DateTime(timezone=True)`, set by the app.
- Enums are `CheckConstraint`s built with `_in(...)`; foreign keys use `_fk()` with
  `ON DELETE RESTRICT`.
- Routers have no prefix (the app mounts them under `/api`). Routes take `ContextDep` /
  `SessionDep`. Errors use the classes in `errors.py`.
- A new migration takes the next free number when it is written; its `down_revision` is
  the real head at that moment.
- LLM calls go through `llm/provider.py` only, with temperature 0. Log tokens and cost,
  **never prompt text**.

## API conventions (Task 1.6; every stage follows them)

- **Closed by default:** every route needs a session except register, login and health.
  Routes name the capability they need with `Depends(require("<capability>"))`.
- **Errors** are problem details (`type`, `title`, `status`, `detail`, `code`, `details`):
  raise the classes in `errors.py`; `code` is the stable part.
- **Lists** return `Page[...]` (`items`, `next_cursor`) and take `cursor` and `limit`
  (`CursorQuery`, `LimitQuery`, `page_of` in `platform/conventions.py`), ordered by
  (time, id).
- **Writes** accept `Idempotency-Key` (middleware; nothing to do per route).
- **Versioned items** need `If-Match: <revision>` on every update or approval: expose a
  `revision`, and call `check_revision` on the locked row inside the update.

## Commands

Backend (from `backend/`):

```
uv sync                      # install, with dev tools
uv run pytest -q             # tests (live tests are skipped by default)
uv run pytest -m live -q     # tests that need the Docker stack; they wipe their database,
                             # so set TZ_DATABASE_URL to a test database such as tzv3_test
uv run ruff check
uv run ruff format --check
uv run mypy
uv run alembic upgrade head
```

Web (from the repo root):

```
pnpm install
pnpm --filter @tz/web run typecheck
pnpm --filter @tz/web run test
pnpm --filter @tz/web run dev       # http://localhost:5173, /api goes to API_PROXY_TARGET (default :8000)
pnpm --filter @tz/web run api:gen   # regenerate hooks in web/src/api/generated after an API change
```

Whole stack (from the repo root, after `cp .env.example .env` and filling it in):

```
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

## Quality gates (CI runs them on every pull request)

- Python: `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check`,
  `uv run mypy`.
- Web: `pnpm --filter @tz/web run typecheck` and `pnpm --filter @tz/web run test`.
- The scorecard (V2) is re-run at the end of every stage that touches documents or AI. A
  stage that regresses is not done.
