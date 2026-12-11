# TestoriumZ V3 — BRD End-to-End Flow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the TZV3 backlog as one end-to-end flow. A BRD goes in. Use cases, acceptance criteria, test cases and test data come out, each approved by a person. Approved cases run in a Test Lab, failures become defects, and the results show up in reports, the dashboard and gap analysis. The work ships in seven stages, and the testing team can start testing after each one.

**Architecture:** Each piece is taken from the side that already does it best.
- **Python `ai-service`** owns *understanding and authoring*: BRD → requirements → use cases → acceptance criteria → test cases → test-data needs. It is already built.
- **Node** owns *storage for execution, the runner, test data, Test Lab, defects, reports, dashboard, gap analysis, navigation and roles*. Much of this already exists in Node.

New code mostly **connects** the two sides (Node pulls approved cases from Python) and fills the gaps neither side has: folders, scheduling, automatic defects, a reports hub, execution-vs-BRD gap analysis, and the 7-module navigation.

**Tech Stack:**
- Node: Express 5, Drizzle/Postgres, Playwright, React 19 + wouter + TanStack Query, Vitest. Hand-written OOXML writers in `lib/exporters/{xlsx,docx}`.
- Python: FastAPI, SQLAlchemy, Celery, pytest, managed with uv.

**Spec:**
- `C:\Users\edlar\Downloads\TestoriumZ V3 – Understanding of the Jira Backlog (TZV3).docx` (tickets TZV3-1 … TZV3-11)
- `C:\Users\edlar\Downloads\Projects\Testpilot-Python\TestPilot-Python-BRD-Flow-Review.docx` (the current state of the Python flow)
- `python/ai-service/docs/modules/test-case-module.md` §5 and §10 (the agreed delivery contract)

## Global Constraints

- pnpm only. Node code must run on **Node v22** (the production floor) and on v26 (the dev box).
- `minimumReleaseAge: 1440` stays. **No new npm dependencies** in this plan. Excel and Word are written with the existing `lib/exporters/xlsx/sheet.ts` and `lib/exporters/docx/ooxml.ts`. Scheduling is done without a cron library.
- Every new Node route under `/projects/...` gets:
  - an `openapi.yaml` entry, followed by `pnpm --filter @workspace/api-spec run codegen`
  - a `POLICY` rule in `artifacts/api-server/src/lib/auth/policy.ts`, placed above the project catch-alls at `:243-244` (`policy.coverage.test.ts` fails otherwise)
- Routes under `/v2/projects/:id/...` follow the existing BRD v2 pattern. They are not in Node's `openapi.yaml`; the frontend calls them with plain `fetch` from `components/brd-v2/v2-api.ts`.
- New DB indexes are declared **in `lib/db/src/schema/`**, so that `push` and `migrate` agree. Every schema change also gets the next numbered SQL file in `lib/db/drizzle/`; the latest today is `0080_business_use_case_document_ids.sql`.
- Python service rules (`python/ai-service/CLAUDE.md`):
  - Design first. Write the decision record `docs/decisions/0078-…` and get the user's approval **before** any Python code.
  - **No git commands in `python/` without explicit permission.**
  - Code must pass `uv run ruff check`, `uv run ruff format --check` and strict `uv run mypy`.
- Python never writes to Node's database. Node **pulls** (`test-case-module.md` §5).
- Every write in an error path is wrapped with `lib/bestEffort.ts` (crash-safety rule from CLAUDE.md).
- Commit subjects are imperative (`AGENTS.md`). Commit only when the user asks. This plan lists commit points; it does not authorise pushing.

## Decisions this plan makes (raise any disagreement before Stage 2)

| # | Decision | Why |
|---|---|---|
| D1 | The Requirements module is **BRD v2 (Python)**. The old Node BRD screens move to an admin-only "Advanced" group and are not deleted. | The Python flow learns each document instead of using fixed patterns. That is TZV3-2's "business-friendly start". |
| D2 | Approved Python cases land in Node's **current test plan** as `status="approved"`, `enabled=true`, `source="brd_v2"`. | A person already approved them in Python; asking for a second approval adds clicks and no safety. The runner needs both flags (`orchestrator.ts:5785`). |
| D3 | Python test-data needs become **draft `test_data_sets` rows** in Node. People complete and approve them on Node's existing Test Data page, which already supports the `auto`, `excel`, `csv` and `db` sources. | This covers TZV3-8's "select data source" and "approve test data" without a new data module. |
| D4 | A suite is a **folder**. Running a folder runs its cases. | The ticket lists both; one concept is simpler to test. |
| D5 | Defects are created **automatically for failed cases** when a run finishes. They use the existing one-defect-per-case table: a fixed defect reopens, a won't-fix defect stays closed. | TZV3-10. This reverses the docstring at `defects.ts:15-18`, so update that docstring. |
| D6 | "Defects vs code" and "execution vs code" gap analysis are **Stage 8: discovery only**. | Nothing reads source code today, and the ticket has no detail. |

## Coverage matrix: every ticket item, where it comes from

| Ticket item | Already in Python | Already in Node | New work (stage.task) |
|---|---|---|---|
| TZV3-2 Upload BRD/PRD | ✅ DUE stages 1–12 | BRD v2 page | 1.1 check, 1.4 hand-over |
| TZV3-2 Generate use cases (BR1 → UC1) | ✅ `modules/use_cases` | | 1.4 |
| TZV3-2 Review / approve use cases | ✅ review API + autopilot | v2 tabs | 1.4 |
| TZV3-2 Generate criteria (BR1 → UC1 → AC1…) | ✅ `modules/acceptance` | | 1.4 |
| TZV3-2 Review / approve criteria | ✅ | v2 tabs | 1.4 |
| TZV3-2 Export / publish | 🟡 requirements only | OOXML writers | **1.3** XLSX/DOCX of BR+UC+AC+TC |
| TZV3-8 Test cases from approved criteria | ✅ `modules/test_cases` | | 2.5 SSE fix |
| TZV3-8 Each case maps to its criterion | ✅ `trace` in delivery | | **2.1** store trace |
| TZV3-8 Table: No / Step / Expected / Data | ✅ steps + data needs | `BusinessTestStep` | **2.4** mapping |
| TZV3-8 Review / approve cases | ✅ (no autopilot) | | |
| TZV3-8 Generate test data | 🟡 data needs only | test-data `generate` | **2.4** bridge to draft sets |
| TZV3-8 Data source: Auto / DB / Excel / CSV | ❌ | ✅ `test_data_sets.source` | **2.4** |
| TZV3-8 Review / approve test data | ❌ | ✅ `/test-data/:id/review` | **2.4** |
| TZV3-9 Import cases into Test Lab | ✅ `GET /tc-sets/{id}/delivery` | ❌ | **2.2–2.4, 2.6** |
| TZV3-9 Folders created by users | | ❌ | **3.1** |
| TZV3-9 Run one / selected / suite | | ✅ `caseIds` subset | **3.2, 3.5** folder run |
| TZV3-9 Schedule runs | | ❌ (unused `scheduleExpression`) | **3.3** |
| TZV3-9 Notifications / reminders | | 🟡 Teams test-send only | **3.4** |
| TZV3-9 Step status, time per step/case/suite | | ✅ `StepJson.status/durationMs` | **3.5** show folder total |
| TZV3-9 History, compare runs | | ✅ `/runs/compare`, `/runs/trends` | **3.6** match by case id |
| TZV3-9 Evidence view / download | | ✅ screenshots, video, recordings, `evidence.zip` | |
| TZV3-9 Fake values differ per run | | ❌ seed fixed at 0 | **2.7** |
| TZV3-10 Automatic defect on failure | | 🟡 manual filing only | **4.1–4.3** |
| TZV3-10 Defects into Jira (optional) | | ✅ `jira/defects/push` | **4.4** auto-push switch |
| TZV3-11 Execution report | | ✅ `report.docx`, junit, analytics | **5.2** Reports page |
| TZV3-11 Defect report | | ❌ | **5.1** |
| Dashboard: live view + history | | ✅ global dashboard, `/jobs/recent` | **5.3** project live panel |
| Gap: execution vs BRD | 🟡 coverage per set | ✅ PRD vs observed | **6.1–6.2** |
| Gap: defects vs code, execution vs code | | ❌ | **8.1** discovery |
| TZV3-1 Seven modules, market names | | pages exist, flat list | **7.1–7.2** |
| TZV3-1 Role access (Admin/BA/Tester/User) | ✅ signed capabilities | ✅ `capabilities.ts` matches exactly | **7.2** hide by role |

## File structure

**New Node files (api-server):**

| File | Responsibility |
|---|---|
| `src/lib/brdV2/pythonClient.ts` | Signed server-to-server calls to Python (reuses `signedHeaders` from `routes/brdV2.ts`) |
| `src/lib/brdV2/deliveryTypes.ts` | Types of Python's delivery payload |
| `src/lib/brdV2/deliveryPlan.ts` | **Pure:** decides insert / update / hold / retire / unchanged per case |
| `src/lib/brdV2/deliveryApply.ts` | Writes the plan to `test_cases` and `test_data_sets` in one transaction |
| `src/lib/brdV2/exportBundle.ts` | Fetches BR/UC/AC/TC from Python, builds XLSX/DOCX |
| `src/lib/brdV2/executionGap.ts` | **Pure:** criterion → cases → latest result verdicts |
| `src/routes/brdV2Native.ts` | Node-native `/v2/projects/:id/...` routes (pull, export, gap), mounted **before** the proxy |
| `src/lib/runs/startRun.ts` | `startPlanRun()`, moved out of `POST /projects/:id/runs` |
| `src/lib/schedules/nextRun.ts` | **Pure:** next fire time for once / daily / weekly rules |
| `src/lib/schedules/scheduler.ts` | 60 s tick: claim due schedules, send reminders, start runs |
| `src/lib/integrations/teamsSend.ts` | `sendTeamsMessage()`, moved out of `routes/teams.ts` |
| `src/lib/defects/fileDefect.ts` | `decideDefectAction()` (pure) and `fileOrRefreshDefect()` |
| `src/lib/defects/autoDefects.ts` | `autoFileDefectsForRun()` |
| `src/routes/testLab.ts` | Folders, folder cases, folder run, schedules |
| `src/routes/reports.ts` | Defect report export |

**New schema:**
- `lib/db/src/schema/testLab.ts`: tables `test_folders`, `test_folder_cases`, `test_schedules`.
- Changes to `projects.ts` (`test_cases`) and `defects.ts`.

**New frontend files (testpilot):**
- `src/pages/test-lab.tsx`
- `src/pages/reports.tsx`
- `src/components/project-nav.ts` (pure nav builder)
- `src/components/brd-v2/v2-send-to-plan.tsx`

**Python changes (after decision 0078 is approved):**
- `modules/requirements/events.py`: stream test-case runs.
- `jobs/llm_worker.py`: export list.

---

# STAGE 1 — Requirements module ready for testing (TZV3-2)

**Delivered to testing:** a project with BRD v2 switched on, where a person can upload a BRD and approve use cases, criteria and test cases, then download one Excel or Word file of the whole chain.

### Task 1.1: Close the unreachable quality endpoint

**Files:**
- Modify: `artifacts/api-server/src/routes/brdV2.ts` (requirements section of `ALLOWED`, next to the `/requirement-sets/(${UUID})/export$` entry at `:94`)
- Test: `artifacts/api-server/src/routes/brdV2.test.ts`

**Interfaces:**
- Consumes: Python `GET /requirement-sets/{id}/quality` (`requirements/review_api.py:710`)
- Produces: `GET /api/v2/projects/:id/requirement-sets/:rsId/quality`

- [ ] **Step 1: Write the failing test** (add it to the allowlist `describe` block in `brdV2.test.ts`)

```ts
it("allows the requirement-set quality summary", () => {
  const id = "01a1875f-4ca6-7730-95f4-93af4bd3f232";
  expect(pythonPath("GET", "12", `/requirement-sets/${id}/quality`)).toBe(`/requirement-sets/${id}/quality`);
  expect(pythonPath("POST", "12", `/requirement-sets/${id}/quality`)).toBeNull();
});
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `pnpm --filter @workspace/api-server exec vitest run src/routes/brdV2.test.ts -t "quality summary"`
Expected: FAIL, because `pythonPath` returns `null` for the GET.

- [ ] **Step 3: Add the allowlist entry** directly under the export entry

```ts
  { method: "GET", path: new RegExp(`^/requirement-sets/(${UUID})/quality$`), to: "/requirement-sets/$1/quality" },
```

- [ ] **Step 4: Run the whole file and confirm it passes**

Run: `pnpm --filter @workspace/api-server exec vitest run src/routes/brdV2.test.ts`
Expected: PASS (all tests).

- [ ] **Step 5: Commit** `git add artifacts/api-server/src/routes/brdV2.ts artifacts/api-server/src/routes/brdV2.test.ts && git commit -m "Allow the BRD v2 requirement quality summary"`

### Task 1.2: A server-side client for Python

The pull (Stage 2), the export (1.3) and the gap analysis (6.1) call Python from Node **themselves**, not on behalf of a browser request. They need the same signed headers.

**Files:**
- Create: `artifacts/api-server/src/lib/brdV2/pythonClient.ts`
- Modify: `artifacts/api-server/src/routes/brdV2.ts`. Export the `Caller` interface (`:192`) if it is not already exported. Do not change `signedHeaders`.
- Test: `artifacts/api-server/src/lib/brdV2/pythonClient.test.ts`

**Interfaces:**
- Consumes: `signedHeaders(secret, method, pathWithQuery, caller, body, now?)` and `Caller {tenant, project, user, role, capabilities}` from `routes/brdV2.ts`. Env vars `AI_SERVICE_URL`, `AI_SERVICE_SHARED_SECRET`, `AI_SERVICE_TENANT` (default `"testpilot"`).
- Produces:
  - `callPython<T>(req: PythonCall): Promise<T>`, which throws `PythonError`
  - `callerFor(projectId: number, user: { userId: number; role: string }, capabilities: readonly string[]): Caller`
  - `class PythonError extends Error { status: number; body: unknown }`

- [ ] **Step 1: Write the failing test**

```ts
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("../logger.js", () => ({ logger: { info: vi.fn(), warn: vi.fn(), error: vi.fn() } }));
import { callPython, callerFor, PythonError } from "./pythonClient.js";

describe("callPython", () => {
  const env = { ...process.env };
  beforeEach(() => {
    process.env.AI_SERVICE_URL = "http://ai.internal:8000";
    process.env.AI_SERVICE_SHARED_SECRET = "test-secret";
  });
  afterEach(() => { process.env = { ...env }; vi.unstubAllGlobals(); });

  it("signs the call and parses JSON", async () => {
    const fetchMock = vi.fn(async () => new Response('{"cases":[]}', { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const out = await callPython<{ cases: unknown[] }>({
      method: "GET", path: "/tc-sets/abc/delivery", caller: callerFor(12, { userId: 7, role: "tester" }, ["view", "generate_plan"]),
    });
    expect(out).toEqual({ cases: [] });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://ai.internal:8000/tc-sets/abc/delivery");
    const headers = init.headers as Record<string, string>;
    expect(headers["X-TP-Project"]).toBe("12");
    expect(headers["X-TP-Signature"]).toMatch(/^[0-9a-f]{64}$/);
  });

  it("raises PythonError with Python's status", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"error":"nope"}', { status: 409 })));
    await expect(callPython({ method: "GET", path: "/x", caller: callerFor(1, { userId: 1, role: "admin" }, ["view"]) }))
      .rejects.toMatchObject({ name: "PythonError", status: 409 });
  });

  it("raises 503 when not configured", async () => {
    delete process.env.AI_SERVICE_URL;
    await expect(callPython({ method: "GET", path: "/x", caller: callerFor(1, { userId: 1, role: "admin" }, ["view"]) }))
      .rejects.toBeInstanceOf(PythonError);
  });
});
```

- [ ] **Step 2: Run it.** `pnpm --filter @workspace/api-server exec vitest run src/lib/brdV2/pythonClient.test.ts`. Expected: FAIL (module not found).

- [ ] **Step 3: Implement**

```ts
import { signedHeaders, type Caller } from "../../routes/brdV2.js";

export interface PythonCall {
  method: "GET" | "POST";
  /** Python path, e.g. "/tc-sets/<uuid>/delivery?since=...". */
  path: string;
  caller: Caller;
  body?: unknown;
  timeoutMs?: number;
}

export class PythonError extends Error {
  override name = "PythonError";
  constructor(public status: number, public body: unknown, message: string) { super(message); }
}

export function callerFor(projectId: number, user: { userId: number; role: string }, capabilities: readonly string[]): Caller {
  return {
    tenant: process.env.AI_SERVICE_TENANT || "testpilot",
    project: String(projectId),
    user: String(user.userId),
    role: user.role,
    capabilities: capabilities.join(","),
  } as Caller;
}

export async function callPython<T>(call: PythonCall): Promise<T> {
  const base = process.env.AI_SERVICE_URL;
  const secret = process.env.AI_SERVICE_SHARED_SECRET;
  if (!base || !secret) throw new PythonError(503, null, "AI service is not configured");
  const body = call.body === undefined ? Buffer.alloc(0) : Buffer.from(JSON.stringify(call.body));
  const headers: Record<string, string> = signedHeaders(secret, call.method, call.path, call.caller, body);
  if (call.body !== undefined) headers["Content-Type"] = "application/json";
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), call.timeoutMs ?? 60_000);
  let res: Response;
  try {
    res = await fetch(base.replace(/\/$/, "") + call.path, {
      method: call.method, headers, body: call.body === undefined ? undefined : body, signal: ctl.signal,
    });
  } catch (err) {
    throw new PythonError(503, null, `AI service unreachable: ${(err as Error).message}`);
  } finally {
    clearTimeout(timer);
  }
  const text = await res.text();
  const parsed: unknown = text ? JSON.parse(text) : null;
  if (!res.ok) throw new PythonError(res.status, parsed, `AI service answered ${res.status}`);
  return parsed as T;
}
```

**Check before Step 4:** open `routes/brdV2.ts:192`. If `Caller.capabilities` is typed `string[]` rather than a comma-joined string, return `[...capabilities]` instead of `.join(",")` and drop the `as Caller`.

- [ ] **Step 4: Run it.** Expected: PASS (3 tests).
- [ ] **Step 5: Commit** `git commit -m "Add a signed server-side client for the AI service"`

### Task 1.3: One Excel or Word file of the whole chain (TZV3-2, step 6)

**Files:**
- Create:
  - `artifacts/api-server/src/lib/brdV2/exportBundle.ts`
  - `artifacts/api-server/src/routes/brdV2Native.ts`
  - Test: `artifacts/api-server/src/lib/brdV2/exportBundle.test.ts`
  - Test: `artifacts/api-server/src/lib/brdV2/__fixtures__/` (JSON captured in Step 1)
- Modify:
  - `artifacts/api-server/src/routes/index.ts:73`. Mount `brdV2NativeRouter` at `/v2` **before** `brdV2Router`.
  - `artifacts/api-server/src/lib/auth/policy.ts`. The existing `^/v2/projects/(\d+)/` GET rule (`:190`) already covers this GET, so no change is needed.
  - `artifacts/testpilot/src/components/brd-v2/v2-export-tab.tsx`. Add "Excel (all)" and "Word (all)" buttons.

**Interfaces:**
- Consumes:
  - `callPython`, `callerFor` (Task 1.2)
  - `buildWorkbook(sheets: SheetSpec[]): Buffer` (`lib/exporters/xlsx/sheet.ts:166`)
  - `DocxBuilder`, `heading1`, `heading2`, `paragraph`, `table` (`lib/exporters/docx/ooxml.ts`)
  - Python reads:
    - `GET /requirement-sets/{id}/export?format=json` → `{set_id, readiness, quality, requirements:[...]}`
    - `GET /requirement-sets/{id}/use-cases`
    - `GET /use-case-sets/{id}/acceptance-criteria`
    - `GET /ac-sets/{id}/test-cases` → `{groups:[{criterion_ref, then, cases:[{ref,title,status,...}]}]}`
- Produces:
  - `GET /api/v2/projects/:id/chain-export?rs=<uuid>&ucs=<uuid>&acs=<uuid>&format=xlsx|docx`
  - `loadChain(caller, ids): Promise<Chain>`
  - `chainToSheets(chain: Chain): SheetSpec[]` (pure)
  - `chainToDocx(chain: Chain): Buffer`

- [ ] **Step 1: Capture real fixtures.** The use-case and criteria list shapes are Pydantic models (`use_cases/api.py SetOut`, `acceptance/api.py:142`). Record the real JSON rather than guessing. On a dev project with an approved chain, run:

```bash
for p in "requirement-sets/$RS/export?format=json" "requirement-sets/$RS/use-cases" "use-case-sets/$UCS/acceptance-criteria" "ac-sets/$ACS/test-cases"; do
  curl -s -b "$COOKIE" "http://localhost:8090/api/v2/projects/$PID/$p" > "artifacts/api-server/src/lib/brdV2/__fixtures__/$(echo $p | tr '/?=' '___').json"
done
```

Then write the `Chain` types in `exportBundle.ts` from those files. Keep only the fields the export prints: ref, statement/title, status, actor, given/when/then, steps.

- [ ] **Step 2: Write the failing test** against the fixtures

```ts
import { describe, expect, it } from "vitest";
import { chainToSheets, chainFromJson } from "./exportBundle.js";
import req from "./__fixtures__/requirement-sets_RS_export_format_json.json";
import ucs from "./__fixtures__/requirement-sets_RS_use-cases.json";
import acs from "./__fixtures__/use-case-sets_UCS_acceptance-criteria.json";
import tcs from "./__fixtures__/ac-sets_ACS_test-cases.json";

describe("chainToSheets", () => {
  const chain = chainFromJson(req, ucs, acs, tcs);
  const sheets = chainToSheets(chain);
  it("has one sheet per level plus traceability", () => {
    expect(sheets.map((s) => s.name)).toEqual(["Traceability", "Requirements", "Use Cases", "Acceptance Criteria", "Test Cases"]);
  });
  it("traces every test case to a criterion ref", () => {
    const trace = sheets[0];
    expect(trace.rows.length).toBeGreaterThan(0);
    for (const row of trace.rows) expect(String(row[2] ?? "")).not.toBe("");
  });
  it("prints Given/When/Then for criteria", () => {
    const ac = sheets[3];
    expect(ac.columns.map((c) => c.header)).toEqual(expect.arrayContaining(["Given", "When", "Then"]));
  });
});
```

(Open `lib/exporters/xlsx/sheet.ts:49-60` and match `SheetSpec`'s real field names (`name`/`columns`/`rows`/`header`) in both the test and the code. Rename them here if the file names them differently.)

- [ ] **Step 3: Run it.** Expected: FAIL (module not found).

- [ ] **Step 4: Implement `exportBundle.ts`.** Keep the parsing in `chainFromJson` and the layout in `chainToSheets`/`chainToDocx`, so the pure parts are testable without the network:

```ts
import { buildWorkbook, type SheetSpec } from "../exporters/xlsx/sheet.js";
import { DocxBuilder, heading1, heading2, paragraph, table } from "../exporters/docx/ooxml.js";
import { callPython } from "./pythonClient.js";
import type { Caller } from "../../routes/brdV2.js";

export interface ChainReq { ref: string; statement: string; status: string }
export interface ChainUc { ref: string; title: string; actor: string | null; status: string; requirementRefs: string[] }
export interface ChainAc { ref: string; useCaseRef: string; given: string; when: string; then: string; type: string; status: string }
export interface ChainTc { ref: string; criterionRef: string; title: string; status: string; steps: { n: number; action: string; expected: string | null }[] }
export interface Chain { requirements: ChainReq[]; useCases: ChainUc[]; criteria: ChainAc[]; testCases: ChainTc[] }

// chainFromJson: map the four fixture shapes into Chain, using the field names seen in Step 1.
// Each mapper takes `unknown`, narrows with small type guards and ignores extra fields.
export function chainFromJson(req: unknown, ucs: unknown, acs: unknown, tcs: unknown): Chain { /* written against Step 1 fixtures */ }

export async function loadChain(caller: Caller, ids: { rs: string; ucs: string; acs: string }): Promise<Chain> {
  const [req, ucs, acs, tcs] = await Promise.all([
    callPython({ method: "GET", path: `/requirement-sets/${ids.rs}/export?format=json`, caller }),
    callPython({ method: "GET", path: `/requirement-sets/${ids.rs}/use-cases`, caller }),
    callPython({ method: "GET", path: `/use-case-sets/${ids.ucs}/acceptance-criteria`, caller }),
    callPython({ method: "GET", path: `/ac-sets/${ids.acs}/test-cases`, caller }),
  ]);
  return chainFromJson(req, ucs, acs, tcs);
}

export function chainToSheets(c: Chain): SheetSpec[] {
  const acByRef = new Map(c.criteria.map((a) => [a.ref, a]));
  const ucByRef = new Map(c.useCases.map((u) => [u.ref, u]));
  const trace = c.testCases.map((t) => {
    const ac = acByRef.get(t.criterionRef);
    const uc = ac ? ucByRef.get(ac.useCaseRef) : undefined;
    return [uc?.requirementRefs.join(", ") ?? "", uc?.ref ?? "", t.criterionRef, t.ref, t.title, t.status];
  });
  return [
    { name: "Traceability", columns: ["Requirement", "Use case", "Criterion", "Test case", "Title", "Status"].map((h) => ({ header: h })), rows: trace },
    { name: "Requirements", columns: ["Ref", "Statement", "Status"].map((h) => ({ header: h })), rows: c.requirements.map((r) => [r.ref, r.statement, r.status]) },
    { name: "Use Cases", columns: ["Ref", "Title", "Actor", "Requirements", "Status"].map((h) => ({ header: h })), rows: c.useCases.map((u) => [u.ref, u.title, u.actor ?? "", u.requirementRefs.join(", "), u.status]) },
    { name: "Acceptance Criteria", columns: ["Ref", "Use case", "Type", "Given", "When", "Then", "Status"].map((h) => ({ header: h })), rows: c.criteria.map((a) => [a.ref, a.useCaseRef, a.type, a.given, a.when, a.then, a.status]) },
    { name: "Test Cases", columns: ["Ref", "Criterion", "Title", "No", "Test step", "Expected result", "Status"].map((h) => ({ header: h })),
      rows: c.testCases.flatMap((t) => t.steps.map((s) => [t.ref, t.criterionRef, t.title, s.n, s.action, s.expected ?? "", t.status])) },
  ];
}

export function chainToXlsx(c: Chain): Buffer { return buildWorkbook(chainToSheets(c)); }

export function chainToDocx(c: Chain): Buffer {
  const doc = new DocxBuilder();
  doc.add(heading1("Requirements, use cases, acceptance criteria and test cases"));
  for (const uc of c.useCases) {
    doc.add(heading2(`${uc.ref} — ${uc.title}`));
    doc.add(paragraph(`Requirements: ${uc.requirementRefs.join(", ") || "—"} · Actor: ${uc.actor ?? "—"} · ${uc.status}`));
    for (const ac of c.criteria.filter((a) => a.useCaseRef === uc.ref)) {
      doc.add(paragraph(`${ac.ref} (${ac.type}, ${ac.status}) — Given ${ac.given}, when ${ac.when}, then ${ac.then}`));
      for (const tc of c.testCases.filter((t) => t.criterionRef === ac.ref)) {
        doc.add(paragraph(`${tc.ref} — ${tc.title} (${tc.status})`));
        doc.add(table([["No", "Test step", "Expected result"], ...tc.steps.map((s) => [String(s.n), s.action, s.expected ?? ""])]));
      }
    }
  }
  return doc.build();
}
```

Before Step 5, open `ooxml.ts:528` (`DocxBuilder`) and `:224` (`table`) and use their real method names (`add`/`build` and the cell type), adjusting the calls above to match.

- [ ] **Step 5: Add the route** in `routes/brdV2Native.ts`

```ts
import { Router, type Request, type Response } from "express";
import { callerFor, PythonError } from "../lib/brdV2/pythonClient.js";
import { loadChain, chainToXlsx, chainToDocx } from "../lib/brdV2/exportBundle.js";
import { capabilitiesFor } from "../lib/auth/capabilities.js";

const router = Router();
const UUID = /^[0-9a-f-]{36}$/i;

export function callerFromReq(req: Request, projectId: number) {
  const auth = req.auth!;
  return callerFor(projectId, { userId: auth.userId, role: auth.role }, capabilitiesFor(auth.role));
}

router.get("/projects/:id/chain-export", async (req: Request, res: Response): Promise<void> => {
  const projectId = Number(req.params.id);
  const { rs, ucs, acs, format = "xlsx" } = req.query as Record<string, string>;
  if (![rs, ucs, acs].every((v) => typeof v === "string" && UUID.test(v)) || !["xlsx", "docx"].includes(format)) {
    res.status(400).json({ error: "rs, ucs, acs must be ids and format xlsx or docx" }); return;
  }
  try {
    const chain = await loadChain(callerFromReq(req, projectId), { rs, ucs, acs });
    const buf = format === "xlsx" ? chainToXlsx(chain) : chainToDocx(chain);
    res.setHeader("Content-Type", format === "xlsx"
      ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
      : "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
    res.setHeader("Content-Disposition", `attachment; filename="brd-chain-${projectId}.${format}"`);
    res.send(buf);
  } catch (err) {
    const status = err instanceof PythonError ? err.status : 500;
    res.status(status).json({ error: (err as Error).message });
  }
});

export default router;
```

Then in `routes/index.ts`, put the native router directly before the existing line 73:

```ts
router.use("/v2", brdV2NativeRouter);   // Node-native v2 routes first
router.use("/v2", brdV2Router);         // existing proxy (line 73)
```

- [ ] **Step 6: Add the export buttons.** In `v2-export-tab.tsx`, next to the requirements export (`:60`), add two links built from the set ids the tab already holds:

```tsx
<a className={btn} href={`${BASE}/v2/projects/${projectId}/chain-export?rs=${rsId}&ucs=${ucsId}&acs=${acsId}&format=xlsx`}>Excel — full chain</a>
<a className={btn} href={`${BASE}/v2/projects/${projectId}/chain-export?rs=${rsId}&ucs=${ucsId}&acs=${acsId}&format=docx`}>Word — full chain</a>
```

Disable both until all three set ids exist, and show the text "Generate test cases first".

- [ ] **Step 7: Run the tests.** Run both `vitest run src/lib/brdV2/exportBundle.test.ts` and `pnpm run typecheck`. Expected: PASS.
- [ ] **Step 8: Commit** `git commit -m "Export the BRD v2 chain as Excel and Word"`

### Task 1.4: Stage 1 hand-over to testing (TZV3-7)

**Files:** Create `docs/testing/brd-v3-stage-1.md`

- [ ] **Step 1: Prepare the environment.**
  - Python stack up: `docker compose -f python/ai-service/docker/docker-compose.yml up -d`, then `/live` must answer on `:8600`.
  - Node `.env` has `AI_SERVICE_URL=http://127.0.0.1:8600` and `AI_SERVICE_SHARED_SECRET` set to the same value as Python's `AI_SERVICE_SHARED_SECRET`.
  - The test project has `testConfig.brdV2Enabled=true` (set it with `PATCH /api/projects/:id`).
- [ ] **Step 2: Re-run the builder's open item.** Re-run project 9 using the command in builder notes entry 78, and record `misses_left_out` and `meaning_changed` against run `01a18ba9…`.
- [ ] **Step 3: Click-through.** Go through all 7 tabs once on a real BRD and record each failure as a bug before handing over.
- [ ] **Step 4: Write `docs/testing/brd-v3-stage-1.md`** with this scenario checklist:
  1. Upload DOCX, PDF and TXT; uploading the same file twice is recognised.
  2. Understanding finishes; the progress bar moves; a failure shows a reason.
  3. Requirements: approve, edit, reject (a reason is needed), bulk approve, autopilot, the quality panel.
  4. Use cases: each traces to at least one BR; approve and reject; re-running never overwrites an approved item (it shows a proposal).
  5. Criteria: Given/When/Then with exactly one Then; types happy_path, negative, boundary, permission, rule.
  6. Test cases: steps with expected results; IDs `UC#-AC#-TC#`; autopilot is **not** offered.
  7. Export: requirements CSV/MD/JSON; full chain Excel and Word open in Office.
  8. Roles: a User cannot press any write button; a Tester cannot upload (`manage_requirements`).
  9. A second version of the BRD shows the impact on existing items.
- [ ] **Step 5: Commit** `git commit -m "Stage 1 BRD v3 test pack"`

---

# STAGE 2 — Test Plan: test cases and test data into Node (TZV3-8, TZV3-9 import)

**Delivered to testing:** a "Send to Test Plan" button on the BRD v2 test-cases tab. Approved cases appear in Node's Test Cases page and can be run. Their data needs appear as draft rows on the Test Data page, which supports the AI, Excel, CSV and database sources, and a person approves them there.

### Task 2.0: Python decision record (gate for Task 2.5)

- [ ] **Step 1:** Write `python/ai-service/docs/decisions/0078-node-pull-and-tc-progress.md`. It must say:
  - (a) the user lifted "do not touch Node yet" (test-case-module §10) for the pull route;
  - (b) `/jobs/{id}/events` streams test-case runs;
  - (c) `delivery` and `tc-deliveries` stay off the browser allowlist and are called only by Node's server.

  Update the status line in `docs/modules/test-case-module.md` §10.
- [ ] **Step 2:** Ask the user to approve 0078. **Do not start Task 2.5 until they do.**

### Task 2.1: Store Python's identity on Node's test cases

**Files:**
- Modify: `lib/db/src/schema/projects.ts`
  - `testCasesTable` (`:644`): add three columns.
  - The index block near `:838`: add one unique index.
- Create: `lib/db/drizzle/0081_test_cases_external_key.sql`
- Modify: `artifacts/api-server/src/lib/agents/orchestrator.ts:4951`. Preserve `source="brd_v2"` on plan regeneration.

**Interfaces:**
- Produces:
  - `testCasesTable.externalKey: text | null`: Python's `logical_case_id`, stable across re-runs
  - `externalUpdatedAt: timestamptz | null`: the case version Node last took
  - `externalTrace: jsonb ExternalTrace | null`
  - `type ExternalTrace = { system: "brd_v2"; setId: string; caseId: string; ref: string; criterionRef: string; criterionId: string; useCaseId: string | null; requirementId: string | null }`

- [ ] **Step 1: Add the columns** (inside the `testCasesTable` column object, after `jiraSyncedAt`)

```ts
    /** Python BRD v2 logical case id (stable across re-runs). Null for Node-authored cases. */
    externalKey: text("external_key"),
    /** Python's updatedAt for the version last pulled; drives "changed upstream". */
    externalUpdatedAt: timestamp("external_updated_at", { withTimezone: true }),
    /** Where the case came from in Python: set, case, criterion, use case, requirement. */
    externalTrace: jsonb("external_trace").$type<ExternalTrace>(),
```

Export `ExternalTrace` from the same file. Add the index next to `test_cases_plan_ref_uniq`:

```ts
    uniqueIndex("test_cases_plan_external_key_uniq").on(t.planId, t.externalKey).where(sql`external_key IS NOT NULL`),
```

- [ ] **Step 2: Write the SQL migration** `0081_test_cases_external_key.sql`

```sql
ALTER TABLE "test_cases" ADD COLUMN IF NOT EXISTS "external_key" text;
ALTER TABLE "test_cases" ADD COLUMN IF NOT EXISTS "external_updated_at" timestamp with time zone;
ALTER TABLE "test_cases" ADD COLUMN IF NOT EXISTS "external_trace" jsonb;
CREATE UNIQUE INDEX IF NOT EXISTS "test_cases_plan_external_key_uniq" ON "test_cases" ("plan_id","external_key") WHERE external_key IS NOT NULL;
```

Register the file in `lib/db/drizzle/meta/_journal.json` the same way `0080` is registered.

- [ ] **Step 3: Keep `brd_v2` cases on regeneration.** In `orchestrator.ts`, after `eq(testCasesTable.source, "imported")` (`:4951`), add:

```ts
              // BRD v2 cases were approved by a person in the AI service; a
              // re-exploration is not consent to drop them (same as "brd").
              eq(testCasesTable.source, "brd_v2")
```

- [ ] **Step 4: Apply the change to the dev database and verify.**
  - Run `pnpm --filter @workspace/db run push`.
  - Then run `psql "$DATABASE_URL" -c "\d test_cases"`. Expected: the three columns and `test_cases_plan_external_key_uniq` are listed.
  - Run `pnpm run typecheck`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Store the BRD v2 case key on test cases"`

### Task 2.2: Delivery payload types and the pure delivery planner

**Files:**
- Create: `artifacts/api-server/src/lib/brdV2/deliveryTypes.ts`
- Create: `artifacts/api-server/src/lib/brdV2/deliveryPlan.ts`
- Test: `artifacts/api-server/src/lib/brdV2/deliveryPlan.test.ts`

**Interfaces:**
- Consumes: Python `GET /tc-sets/{id}/delivery` (shape copied from `test_cases/api.py:284-377`)
- Produces:
  - `DeliveryPayload`, `DeliveredCase`
  - `ExistingCase = { id: number; externalKey: string; externalUpdatedAt: Date | null; editCount: number; enabled: boolean }`
  - `planDelivery(existing: ExistingCase[], payload: DeliveryPayload): DeliveryPlan`
  - `DeliveryPlan = { insert: DeliveredCase[]; update: { id: number; c: DeliveredCase }[]; hold: { id: number; c: DeliveredCase }[]; retire: number[]; unchanged: number }`

- [ ] **Step 1: Write the types** in `deliveryTypes.ts`

```ts
export interface DeliveredStep { stepNumber: number; action: string; expectedResult: string | null; actor: string | null }
export interface DeliveredData { name: string; kind: "value" | "real"; fake_kind: string | null; value: string | null; description: string | null; example: string | null }
export interface DeliveredCase {
  key: string; id: string; ref: string; title: string; category: string; priority: string; kind: string;
  caseKind: "automated" | "manual"; source: string; objective: string | null; variantLabel: string;
  preconditions: string[]; expectedResult: string; testType: string | null; generatedBy: string;
  steps: DeliveredStep[]; scriptContent: null; status: string; enabled: boolean; roleName: string | null;
  trace: { criterionRef: string; criterionId: string; useCaseId: string | null; requirementId: string | null };
  updatedAt: string; testData: DeliveredData[];
}
export interface DeliveryPayload {
  set_id: string;
  cases: DeliveredCase[];
  retired: { key: string; ref: string; status: string; updatedAt: string }[];
}
```

- [ ] **Step 2: Write the failing test**

```ts
import { describe, expect, it } from "vitest";
import { planDelivery } from "./deliveryPlan.js";
import type { DeliveredCase, DeliveryPayload } from "./deliveryTypes.js";

const c = (key: string, updatedAt = "2026-12-01T00:00:00Z"): DeliveredCase => ({
  key, id: `id-${key}`, ref: `UC1-AC1-TC${key}`, title: `T${key}`, category: "business", priority: "medium", kind: "ui",
  caseKind: "automated", source: "brd_v2", objective: null, variantLabel: "main", preconditions: [], expectedResult: "ok",
  testType: "happy_path", generatedBy: "model", steps: [{ stepNumber: 1, action: "Open login", expectedResult: null, actor: null }],
  scriptContent: null, status: "draft", enabled: false, roleName: null,
  trace: { criterionRef: "UC1-AC1", criterionId: "ac", useCaseId: "uc", requirementId: "br" }, updatedAt, testData: [],
});
const payload = (cases: DeliveredCase[], retired: string[] = []): DeliveryPayload =>
  ({ set_id: "s", cases, retired: retired.map((key) => ({ key, ref: key, status: "rejected", updatedAt: "2026-12-02T00:00:00Z" })) });
const old = new Date("2026-11-01T00:00:00Z");

describe("planDelivery", () => {
  it("inserts a case Node has never seen", () => {
    expect(planDelivery([], payload([c("1")])).insert.map((x) => x.key)).toEqual(["1"]);
  });
  it("updates a changed case nobody edited in Node", () => {
    const p = planDelivery([{ id: 5, externalKey: "1", externalUpdatedAt: old, editCount: 0, enabled: true }], payload([c("1")]));
    expect(p.update).toEqual([{ id: 5, c: c("1") }]);
  });
  it("holds a changed case a person edited in Node", () => {
    const p = planDelivery([{ id: 5, externalKey: "1", externalUpdatedAt: old, editCount: 2, enabled: true }], payload([c("1")]));
    expect(p.hold.map((h) => h.id)).toEqual([5]);
    expect(p.update).toEqual([]);
  });
  it("leaves an unchanged case alone", () => {
    const same = new Date("2026-12-01T00:00:00Z");
    const p = planDelivery([{ id: 5, externalKey: "1", externalUpdatedAt: same, editCount: 0, enabled: true }], payload([c("1")]));
    expect(p.unchanged).toBe(1);
  });
  it("retires a case Python withdrew, never deletes it", () => {
    const p = planDelivery([{ id: 9, externalKey: "7", externalUpdatedAt: old, editCount: 0, enabled: true }], payload([], ["7"]));
    expect(p.retire).toEqual([9]);
  });
  it("ignores a retired key Node never took", () => {
    expect(planDelivery([], payload([], ["7"])).retire).toEqual([]);
  });
});
```

- [ ] **Step 3: Run it.** `pnpm --filter @workspace/api-server exec vitest run src/lib/brdV2/deliveryPlan.test.ts`. Expected: FAIL.

- [ ] **Step 4: Implement** `deliveryPlan.ts`

```ts
import type { DeliveredCase, DeliveryPayload } from "./deliveryTypes.js";

export interface ExistingCase { id: number; externalKey: string; externalUpdatedAt: Date | null; editCount: number; enabled: boolean }
export interface DeliveryPlan {
  insert: DeliveredCase[];
  update: { id: number; c: DeliveredCase }[];
  hold: { id: number; c: DeliveredCase }[];
  retire: number[];
  unchanged: number;
}

/** Rules from test-case-module.md §5: new → insert; changed and untouched in Node → update;
 *  changed but edited in Node → hold (needsReReview); withdrawn → retire (soft). Never delete. */
export function planDelivery(existing: ExistingCase[], payload: DeliveryPayload): DeliveryPlan {
  const byKey = new Map(existing.map((e) => [e.externalKey, e]));
  const plan: DeliveryPlan = { insert: [], update: [], hold: [], retire: [], unchanged: 0 };
  for (const c of payload.cases) {
    const e = byKey.get(c.key);
    if (!e) { plan.insert.push(c); continue; }
    const changed = !e.externalUpdatedAt || new Date(c.updatedAt).getTime() > e.externalUpdatedAt.getTime();
    if (!changed) plan.unchanged++;
    else if (e.editCount > 0) plan.hold.push({ id: e.id, c });
    else plan.update.push({ id: e.id, c });
  }
  for (const r of payload.retired) {
    const e = byKey.get(r.key);
    if (e && e.enabled) plan.retire.push(e.id);
  }
  return plan;
}
```

- [ ] **Step 5: Run it.** Expected: PASS (6 tests).
- [ ] **Step 6: Commit** `git commit -m "Plan BRD v2 case delivery as insert, update, hold or retire"`

### Task 2.3: Fake values differ per run (needed before testers run data cases)

`executionAgent.ts:1447-1448` passes seed `0`, so every run types the same "random" email (`test-case-module.md` §10 parked item 2).

**Files:**
- Modify: `artifacts/api-server/src/lib/agents/executionAgent.ts`. Add `fakeSeed?: number` to the `RunConfig` type (`:193`), and pass it at `:1447-1448`.
- Modify: `artifacts/api-server/src/lib/agents/orchestrator.ts`. Where `runTestExecution` builds the `RunConfig` it passes to `runCases` (search the function for `runCases(`), add `fakeSeed: runId`.
- Test: `artifacts/api-server/src/lib/agents/executionAgent.fakeSeed.test.ts`

- [ ] **Step 1: Write the failing test** (`interpolate` is exported at `:349`; if not, export it)

```ts
import { describe, expect, it } from "vitest";
import { interpolate } from "./executionAgent.js";

describe("interpolate fake seed", () => {
  it("gives different fake emails for different seeds", () => {
    const a = interpolate("{{fake:email}}", {}, 101, null);
    const b = interpolate("{{fake:email}}", {}, 102, null);
    expect(a).not.toBe(b);
    expect(interpolate("{{fake:email}}", {}, 101, null)).toBe(a); // stable within a run
  });
});
```

- [ ] **Step 2: Run it.** If it passes already, the seed plumbing is the only gap; carry on.
- [ ] **Step 3: Change `:1447-1448`.** Make `0` into `config.fakeSeed ?? 0`. `interpretAndRunSteps` already receives `config`.
- [ ] **Step 4: Add `fakeSeed: runId`** to the run config in `orchestrator.ts`.
- [ ] **Step 5: Run the tests.** Run `vitest run src/lib/agents/executionAgent` (all tests in that folder prefix) and `pnpm run typecheck`. Expected: PASS.
- [ ] **Step 6: Commit** `git commit -m "Seed fake test values per run"`

### Task 2.4: Apply a delivery: cases and draft test data

**Files:**
- Create: `artifacts/api-server/src/lib/brdV2/deliveryApply.ts`
- Test: `artifacts/api-server/src/lib/brdV2/deliveryApply.test.ts`
- Modify: `artifacts/api-server/src/routes/manualCases.ts:99`. Export `ensurePlanId` if it is not exported.

**Interfaces:**
- Consumes:
  - `planDelivery` (2.2), `ensurePlanId(projectId): Promise<number>` (`manualCases.ts:99`)
  - `testCasesTable`
  - `testDataSetsTable` (`lib/db/src/schema/fixtures.ts:101`; `source` is one of auto|excel|csv|db; `status` draft|approved)
- Produces:
  - `toCaseRow(planId: number, setId: string, c: DeliveredCase)` (pure)
  - `toDataSetRow(projectId: number, caseId: number, c: DeliveredCase)` (pure; returns null when there is no data)
  - `applyDelivery(projectId: number, payload: DeliveryPayload): Promise<DeliveryResult>`
  - `DeliveryResult = { planId: number; inserted: number; updated: number; held: number; retired: number; unchanged: number; dataSets: number; reports: { case_id: string; node_case_id: string; action: string; case_updated_at: string }[] }`

- [ ] **Step 1: Write the failing test** (the pure mappers; DB writes are covered in 2.6's route test)

```ts
import { describe, expect, it } from "vitest";
import { toCaseRow, toDataSetRow } from "./deliveryApply.js";
import type { DeliveredCase } from "./deliveryTypes.js";

const base: DeliveredCase = {
  key: "k1", id: "c1", ref: "UC1-AC2-TC1", title: "Login works", category: "business", priority: "high", kind: "ui",
  caseKind: "automated", source: "brd_v2", objective: "Prove login", variantLabel: "main", preconditions: ["User exists"],
  expectedResult: "Dashboard shown", testType: "happy_path", generatedBy: "model",
  steps: [{ stepNumber: 1, action: "Sign in as {{customer}}", expectedResult: "Dashboard shown", actor: "Customer" }],
  scriptContent: null, status: "draft", enabled: false, roleName: null,
  trace: { criterionRef: "UC1-AC2", criterionId: "ac2", useCaseId: "uc1", requirementId: "br1" },
  updatedAt: "2026-12-01T10:00:00Z",
  testData: [{ name: "customer", kind: "real", fake_kind: null, value: null, description: "An existing customer", example: "jane@acme.test" }],
};

describe("toCaseRow", () => {
  const row = toCaseRow(3, "set-1", base);
  it("is runnable at once (approved in Python, decision D2)", () => {
    expect(row).toMatchObject({ planId: 3, status: "approved", enabled: true, source: "brd_v2", scriptContent: null, kind: "ui" });
  });
  it("keeps Node's step shape and a V2 ref that cannot clash with BR-style refs", () => {
    expect(row.steps).toEqual([{ stepNumber: 1, action: "Sign in as {{customer}}", expectedResult: "Dashboard shown" }]);
    expect(row.ref).toBe("V2-UC1-AC2-TC1");
  });
  it("records identity and trace", () => {
    expect(row.externalKey).toBe("k1");
    expect(row.externalTrace).toMatchObject({ system: "brd_v2", setId: "set-1", caseId: "c1", criterionRef: "UC1-AC2" });
  });
});

describe("toDataSetRow", () => {
  it("proposes a draft auto data set with one row of examples", () => {
    expect(toDataSetRow(12, 40, base)).toMatchObject({
      projectId: 12, caseId: 40, source: "auto", status: "draft", sourceRef: "brd_v2:k1",
      columns: ["customer"], rows: [{ customer: "jane@acme.test" }],
    });
  });
  it("returns null when the case needs no data", () => {
    expect(toDataSetRow(12, 40, { ...base, testData: [] })).toBeNull();
  });
});
```

- [ ] **Step 2: Run it.** Expected: FAIL.

- [ ] **Step 3: Implement**

```ts
import { and, eq, inArray, isNotNull } from "drizzle-orm";
import { db, testCasesTable, testDataSetsTable } from "@workspace/db";
import { ensurePlanId } from "../../routes/manualCases.js";
import { planDelivery } from "./deliveryPlan.js";
import type { DeliveredCase, DeliveryPayload } from "./deliveryTypes.js";

export function toCaseRow(planId: number, setId: string, c: DeliveredCase) {
  return {
    planId,
    ref: `V2-${c.ref}`,
    title: c.title.slice(0, 500),
    objective: c.objective,
    variantLabel: c.variantLabel,
    preconditions: c.preconditions,
    steps: c.steps.map((s) => ({ stepNumber: s.stepNumber, action: s.action, expectedResult: s.expectedResult })),
    expectedResult: c.expectedResult,
    testType: c.testType,
    priority: c.priority,
    category: "business",
    kind: "ui",
    caseKind: c.caseKind,
    generatedBy: c.generatedBy,
    scriptContent: null,
    source: "brd_v2",
    status: "approved",
    enabled: true,
    roleName: c.roleName,
    externalKey: c.key,
    externalUpdatedAt: new Date(c.updatedAt),
    externalTrace: { system: "brd_v2" as const, setId, caseId: c.id, ref: c.ref, ...c.trace },
  };
}

export function toDataSetRow(projectId: number, caseId: number, c: DeliveredCase) {
  if (c.testData.length === 0) return null;
  const columns = c.testData.map((d) => d.name);
  const row = Object.fromEntries(c.testData.map((d) => [d.name, d.value ?? d.example ?? ""]));
  return { projectId, caseId, name: `${c.ref} data`, source: "auto", sourceRef: `brd_v2:${c.key}`, columns, rows: [row], status: "draft" };
}

export interface DeliveryResult {
  planId: number; inserted: number; updated: number; held: number; retired: number; unchanged: number; dataSets: number;
  reports: { case_id: string; node_case_id: string; action: string; case_updated_at: string }[];
}

export async function applyDelivery(projectId: number, payload: DeliveryPayload): Promise<DeliveryResult> {
  const planId = await ensurePlanId(projectId);
  const existing = await db.select({
    id: testCasesTable.id, externalKey: testCasesTable.externalKey, externalUpdatedAt: testCasesTable.externalUpdatedAt,
    editCount: testCasesTable.editCount, enabled: testCasesTable.enabled,
  }).from(testCasesTable).where(and(eq(testCasesTable.planId, planId), isNotNull(testCasesTable.externalKey)));
  const plan = planDelivery(existing.map((e) => ({ ...e, externalKey: e.externalKey! })), payload);
  const result: DeliveryResult = { planId, inserted: 0, updated: 0, held: 0, retired: 0, unchanged: plan.unchanged, dataSets: 0, reports: [] };

  await db.transaction(async (tx) => {
    for (const c of plan.insert) {
      const [row] = await tx.insert(testCasesTable).values(toCaseRow(planId, payload.set_id, c)).returning({ id: testCasesTable.id });
      result.inserted++;
      result.reports.push({ case_id: c.id, node_case_id: String(row.id), action: "created", case_updated_at: c.updatedAt });
      const data = toDataSetRow(projectId, row.id, c);
      if (data) { await tx.insert(testDataSetsTable).values(data); result.dataSets++; }
    }
    for (const { id, c } of plan.update) {
      const { planId: _p, ...fields } = toCaseRow(planId, payload.set_id, c);
      await tx.update(testCasesTable).set({ ...fields, updatedAt: new Date() }).where(eq(testCasesTable.id, id));
      result.updated++;
      result.reports.push({ case_id: c.id, node_case_id: String(id), action: "updated", case_updated_at: c.updatedAt });
    }
    for (const { id, c } of plan.hold) {
      await tx.update(testCasesTable).set({ needsReReview: true, externalUpdatedAt: new Date(c.updatedAt) }).where(eq(testCasesTable.id, id));
      result.held++;
      result.reports.push({ case_id: c.id, node_case_id: String(id), action: "held_for_review", case_updated_at: c.updatedAt });
    }
    if (plan.retire.length) {
      await tx.update(testCasesTable)
        .set({ enabled: false, disabledReason: "Withdrawn in BRD v2", obsoleteAt: new Date() })
        .where(inArray(testCasesTable.id, plan.retire));
      result.retired = plan.retire.length;
    }
  });
  return result;
}
```

- [ ] **Step 4: Run it.** Expected: PASS (5 tests). Also run `pnpm run typecheck`.
- [ ] **Step 5: Commit** `git commit -m "Apply BRD v2 deliveries to test cases and draft test data"`

### Task 2.5: Python: stream test-case run progress (after 0078 is approved)

**Files:**
- Modify: `python/ai-service/src/ai_service/modules/requirements/events.py:30-39` (`run_kinds()`)
- Modify: `python/ai-service/src/ai_service/jobs/llm_worker.py:65-79` (`__all__`)
- Test: `python/ai-service/tests/test_events_run_kinds.py`

- [ ] **Step 1: Write the failing test**

```python
from ai_service.modules.requirements.events import run_kinds
from ai_service.modules.test_cases.models import TcRun


def test_test_case_runs_stream_progress() -> None:
    kinds = {model: steps for model, steps in run_kinds()}
    assert TcRun in kinds
    assert kinds[TcRun] == ("queued", "write", "done")
```

- [ ] **Step 2: Run it.** `cd python/ai-service && uv run pytest tests/test_events_run_kinds.py -q`. Expected: FAIL (`TcRun` not in kinds).
- [ ] **Step 3: Implement.** In `run_kinds()`, import `TcRun` locally the way the other run models are imported there, and append `(TcRun, ("queued", "write", "done"))`. In `llm_worker.py`, add `"run_test_cases_task"` to `__all__`.
- [ ] **Step 4: Run the checks.** Run `uv run pytest -q`, then `uv run ruff check src tests`, then `uv run mypy`. Expected: all pass.
- [ ] **Step 5:** Update the stage status table in `docs/README.md` (mark test cases "built"), then **ask the user for permission** before committing in `python/`.

### Task 2.6: The pull route and the "Send to Test Plan" button

**Files:**
- Modify: `artifacts/api-server/src/routes/brdV2Native.ts`. Add `POST /projects/:id/tc-sets/:setId/pull`.
- Modify: `artifacts/api-server/src/lib/auth/policy.ts`. Add one rule **above** the generic `/v2/projects/` WRITE rule (`:189`).
- Test: `artifacts/api-server/src/routes/brdV2Native.pull.test.ts`
- Create: `artifacts/testpilot/src/components/brd-v2/v2-send-to-plan.tsx`
- Modify: `artifacts/testpilot/src/components/brd-v2/v2-test-cases-tab.tsx`. Render the button above the case list.

**Interfaces:**
- Consumes:
  - `callPython` (1.2), `applyDelivery` (2.4)
  - Python `GET /tc-sets/{id}/delivery` and `POST /tc-deliveries`
- Produces: `POST /api/v2/projects/:id/tc-sets/:setId/pull` → `200 DeliveryResult` (without `reports`)

- [ ] **Step 1: Add the policy rule.** A Tester or BA may pull (`generate_plan`); the general v2 write rule would demand `manage_requirements`, which a Tester lacks.

```ts
  { methods: WRITE, pattern: R(String.raw`^/v2/projects/(\d+)/tc-sets/[0-9a-f-]{36}/pull$`), capability: "generate_plan", scope: "project" },
```

- [ ] **Step 2: Write the failing route test.** Use the same handler-lookup pattern as `routes/testpilot.runSelection.test.ts`; mock both modules.

```ts
import { describe, expect, it, vi } from "vitest";
const { callPython, applyDelivery } = vi.hoisted(() => ({ callPython: vi.fn(), applyDelivery: vi.fn() }));
vi.mock("../lib/brdV2/pythonClient.js", () => ({ callPython, callerFor: () => ({}), PythonError: class extends Error { status = 503; } }));
vi.mock("../lib/brdV2/deliveryApply.js", () => ({ applyDelivery }));
vi.mock("../lib/brdV2/exportBundle.js", () => ({ loadChain: vi.fn(), chainToXlsx: vi.fn(), chainToDocx: vi.fn() }));
import router from "./brdV2Native.js";

const handler = router.stack.find((l: any) => l.route?.path === "/projects/:id/tc-sets/:setId/pull")!.route.stack[0].handle;
const SET = "01a1875f-4ca6-7730-95f4-93af4bd3f232";

function call() {
  const res: any = { statusCode: 200, body: undefined, status(c: number) { this.statusCode = c; return this; }, json(b: unknown) { this.body = b; return this; } };
  const req: any = { params: { id: "12", setId: SET }, auth: { userId: 7, role: "tester" }, query: {} };
  return handler(req, res).then(() => res);
}

describe("POST pull", () => {
  it("pulls, applies and reports back", async () => {
    callPython.mockResolvedValueOnce({ set_id: SET, cases: [], retired: [] }).mockResolvedValueOnce({ results: [] });
    applyDelivery.mockResolvedValueOnce({ planId: 3, inserted: 2, updated: 0, held: 0, retired: 0, unchanged: 0, dataSets: 1,
      reports: [{ case_id: "a", node_case_id: "40", action: "created", case_updated_at: "2026-12-01T00:00:00Z" }] });
    const res = await call();
    expect(res.statusCode).toBe(200);
    expect(res.body).toEqual({ planId: 3, inserted: 2, updated: 0, held: 0, retired: 0, unchanged: 0, dataSets: 1 });
    expect(callPython.mock.calls[0][0]).toMatchObject({ method: "GET", path: `/tc-sets/${SET}/delivery` });
    expect(callPython.mock.calls[1][0]).toMatchObject({ method: "POST", path: "/tc-deliveries" });
  });
  it("does not report back when nothing changed", async () => {
    callPython.mockReset().mockResolvedValueOnce({ set_id: SET, cases: [], retired: [] });
    applyDelivery.mockResolvedValueOnce({ planId: 3, inserted: 0, updated: 0, held: 0, retired: 0, unchanged: 4, dataSets: 0, reports: [] });
    await call();
    expect(callPython).toHaveBeenCalledTimes(1);
  });
});
```

- [ ] **Step 3: Run it.** Expected: FAIL (route not found).

- [ ] **Step 4: Implement the route** in `brdV2Native.ts`

```ts
import { applyDelivery } from "../lib/brdV2/deliveryApply.js";
import type { DeliveryPayload } from "../lib/brdV2/deliveryTypes.js";
import { bestEffort } from "../lib/bestEffort.js";

router.post("/projects/:id/tc-sets/:setId/pull", async (req: Request, res: Response): Promise<void> => {
  const projectId = Number(req.params.id);
  const setId = String(req.params.setId);
  if (!Number.isInteger(projectId) || !UUID.test(setId)) { res.status(400).json({ error: "Invalid id" }); return; }
  const caller = callerFromReq(req, projectId);
  try {
    const payload = await callPython<DeliveryPayload>({ method: "GET", path: `/tc-sets/${setId}/delivery`, caller });
    const { reports, ...summary } = await applyDelivery(projectId, payload);
    // Python records what Node did. Losing this report only costs the "pulled" marker, so never fail the pull on it.
    for (let i = 0; i < reports.length; i += 1000) {
      const chunk = reports.slice(i, i + 1000);
      await bestEffort("tc-deliveries report", () =>
        callPython({ method: "POST", path: "/tc-deliveries", caller, body: { deliveries: chunk } }));
    }
    res.json(summary);
  } catch (err) {
    res.status(err instanceof PythonError ? err.status : 500).json({ error: (err as Error).message });
  }
});
```

Open `lib/bestEffort.ts` and match its real signature (label + thunk, or thunk only).

- [ ] **Step 5: Run it.** Run `vitest run src/routes/brdV2Native.pull.test.ts src/lib/auth/policy.coverage.test.ts`. Expected: PASS.

- [ ] **Step 6: Add the frontend button** `v2-send-to-plan.tsx`

```tsx
import { useState } from "react";
import { Button } from "@/components/ui/button";

type Summary = { planId: number; inserted: number; updated: number; held: number; retired: number; unchanged: number; dataSets: number };

export function SendToPlan({ projectId, tcSetId, approvedCount }: { projectId: string; tcSetId: string; approvedCount: number }) {
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<Summary | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function send() {
    setBusy(true); setErr(null);
    try {
      const r = await fetch(`${import.meta.env.BASE_URL}api/v2/projects/${projectId}/tc-sets/${tcSetId}/pull`, { method: "POST", credentials: "include" });
      const body = await r.json();
      if (!r.ok) throw new Error(body.error ?? `HTTP ${r.status}`);
      setOut(body);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button onClick={send} disabled={busy || approvedCount === 0}>{busy ? "Sending…" : `Send ${approvedCount} approved to Test Plan`}</Button>
      {out && <span>{out.inserted} added, {out.updated} updated, {out.held} need review, {out.retired} retired, {out.dataSets} test-data sets to complete. <a href={`${import.meta.env.BASE_URL}projects/${projectId}/test-cases`}>Open Test Plan</a></span>}
      {err && <span role="alert">Could not send: {err}</span>}
    </div>
  );
}
```

Check `v2-api.ts` for how the other v2 calls build the base URL, and use that helper instead of `import.meta.env.BASE_URL` if it differs. Render `<SendToPlan>` in `v2-test-cases-tab.tsx` above the groups, passing the tc-set id and the approved count the tab already computes. Hide the button for users without `generate_plan` (`useAuth().can("generate_plan")`).

- [ ] **Step 7: Add a frontend test** `v2-send-to-plan.test.tsx`: mock `fetch`, click the button, and assert the summary text "2 added". Run it with `pnpm --filter @workspace/testpilot exec vitest run src/components/brd-v2/v2-send-to-plan.test.tsx`. Expected: PASS.
- [ ] **Step 8: Commit** `git commit -m "Send approved BRD v2 test cases to the test plan"`

### Task 2.7: Stage 2 hand-over to testing

- [ ] Write `docs/testing/brd-v3-stage-2.md` with these scenarios:
  1. Send 10 approved cases: 10 appear on Test Cases with `V2-` refs, enabled and approved.
  2. Send again with no change: "0 added, 0 updated".
  3. Edit a case in Python, approve it, and send: Node updates it.
  4. Edit the same case in Node first, then send a Python change: it is marked "needs review", and Node's edit is kept.
  5. Reject a case in Python and send: Node disables it with reason "Withdrawn in BRD v2"; it is not deleted.
  6. A case with a `{{customer}}` data need:
     - a draft data set appears on Test Data;
     - running before approval gives **blocked: missing test data**;
     - after approval it runs.
  7. Replace the AI data with a CSV, an Excel file and a DB query on the Test Data page; approve each and run.
  8. Run the same case twice: fake emails differ between runs.
  9. A Tester can send; a User cannot (the button is hidden and the API returns 403).
  10. Re-run exploration: the `brd_v2` cases survive.

---

# STAGE 3 — Test Lab: folders, suites, scheduling, reminders, history (TZV3-9)

**Delivered to testing:** a Test Lab page. Users make folders, put cases in them, and run one case, a selection or a whole folder. They can schedule a folder or selection once, daily or weekly, get a Teams reminder before it runs and a Teams message when it finishes, and see step status, timings, history, comparison and evidence.

### Task 3.1: Folder and schedule tables

**Files:**
- Create: `lib/db/src/schema/testLab.ts`
- Modify: `lib/db/src/schema/index.ts`. Export it.
- Create: `lib/db/drizzle/0082_test_lab.sql` (and the journal entry)

- [ ] **Step 1: Write the schema**

```ts
import { sql } from "drizzle-orm";
import { boolean, index, integer, jsonb, pgTable, serial, text, timestamp, uniqueIndex } from "drizzle-orm/pg-core";
import { projectsTable, testCasesTable, testPlansTable, testRunsTable } from "./projects";
import { teamsConnectionsTable } from "./integrations";

/** A user-made folder of test cases. A folder is also a suite: running it runs its cases. */
export const testFoldersTable = pgTable("test_folders", {
  id: serial("id").primaryKey(),
  projectId: integer("project_id").notNull().references(() => projectsTable.id, { onDelete: "cascade" }),
  parentId: integer("parent_id"),
  name: text("name").notNull(),
  createdByUserId: integer("created_by_user_id"),
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
}, (t) => [
  index("test_folders_project_idx").on(t.projectId),
  uniqueIndex("test_folders_sibling_name_uniq").on(t.projectId, sql`coalesce(${t.parentId}, 0)`, t.name),
]);

export const testFolderCasesTable = pgTable("test_folder_cases", {
  folderId: integer("folder_id").notNull().references(() => testFoldersTable.id, { onDelete: "cascade" }),
  caseId: integer("case_id").notNull().references(() => testCasesTable.id, { onDelete: "cascade" }),
  position: integer("position").notNull().default(0),
}, (t) => [uniqueIndex("test_folder_cases_uniq").on(t.folderId, t.caseId)]);

export type ScheduleRule =
  | { kind: "once"; at: string }                         // ISO instant
  | { kind: "daily"; time: string }                      // "HH:MM" local
  | { kind: "weekly"; days: number[]; time: string };    // 0=Sun..6=Sat, local

export const testSchedulesTable = pgTable("test_schedules", {
  id: serial("id").primaryKey(),
  projectId: integer("project_id").notNull().references(() => projectsTable.id, { onDelete: "cascade" }),
  name: text("name").notNull(),
  planId: integer("plan_id").references(() => testPlansTable.id, { onDelete: "set null" }),
  folderId: integer("folder_id").references(() => testFoldersTable.id, { onDelete: "cascade" }),
  caseIds: jsonb("case_ids").$type<number[]>(),
  rule: jsonb("rule").$type<ScheduleRule>().notNull(),
  /** Minutes east of UTC captured from the creator's browser; DST changes are not followed (documented). */
  utcOffsetMinutes: integer("utc_offset_minutes").notNull().default(0),
  nextRunAt: timestamp("next_run_at", { withTimezone: true }),
  remindMinutesBefore: integer("remind_minutes_before"),
  reminderSentFor: timestamp("reminder_sent_for", { withTimezone: true }),
  teamsConnectionId: integer("teams_connection_id").references(() => teamsConnectionsTable.id, { onDelete: "set null" }),
  enabled: boolean("enabled").notNull().default(true),
  lastRunId: integer("last_run_id").references(() => testRunsTable.id, { onDelete: "set null" }),
  lastError: text("last_error"),
  createdByUserId: integer("created_by_user_id"),
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
}, (t) => [index("test_schedules_due_idx").on(t.enabled, t.nextRunAt)]);
```

- [ ] **Step 2: Write `0082_test_lab.sql`.** It is the same three tables in SQL. Generate it with `pnpm --filter @workspace/db exec drizzle-kit generate --name test_lab`, then rename the file to `0082_test_lab.sql` and check that it contains only these three tables.
- [ ] **Step 3: Apply and check.** Run `pnpm --filter @workspace/db run push`, then `pnpm run typecheck`. Expected: PASS.
- [ ] **Step 4: Commit** `git commit -m "Add Test Lab folder and schedule tables"`

### Task 3.2: Move run-starting into one function

The scheduler (3.3) and folder runs (3.5) must start runs exactly the way `POST /projects/:id/runs` does, including the checks at `testpilot.ts:2313-2333`.

**Files:**
- Create: `artifacts/api-server/src/lib/runs/startRun.ts`
- Modify: `artifacts/api-server/src/routes/testpilot.ts:2254-2385`. The handler becomes a call to `startPlanRun`.
- Test: the existing `routes/testpilot.runSelection.test.ts` must still pass unchanged. Add `src/lib/runs/startRun.test.ts`.

**Interfaces:**
- Produces:

```ts
export interface StartRunInput {
  projectId: number; planId?: number | null; caseIds?: number[] | null; autoHeal?: boolean;
  includeUnverified?: boolean; dataDrivenRowId?: number | null; startedByUserId: number | null;
}
export type StartRunResult =
  | { ok: true; run: typeof testRunsTable.$inferSelect; jobId: number }
  | { ok: false; status: 400 | 404 | 409; error: string; detail?: unknown };
export async function startPlanRun(input: StartRunInput): Promise<StartRunResult>;
```

- [ ] **Step 1: Write the failing test** `startRun.test.ts`. Copy the `mockDb` / `vi.mock("@workspace/db")` scaffolding from `testpilot.runSelection.test.ts` (its `vi.hoisted` block). Assert that:
  - `startPlanRun({ projectId: 12, caseIds: [999], startedByUserId: 7 })` returns `{ ok: false, status: 400 }` when case 999 is not in the plan;
  - a valid call returns `ok: true` and invokes the mocked `launchJob` once with label `"test-execution"`.
- [ ] **Step 2: Run it.** Expected: FAIL (module missing).
- [ ] **Step 3: Move the code.** Move the body of the route handler from after the request parsing down to (but not including) `res.status(202).json(...)` into `startPlanRun`.
  - Replace each early `res.status(n).json({error})` with `return { ok: false, status: n, error }`.
  - The handler keeps parsing `StartRunBody` and auth, then becomes:

```ts
const out = await startPlanRun({ projectId: id, planId: body.planId ?? null, caseIds: body.caseIds ?? null,
  autoHeal: body.autoHeal ?? false, includeUnverified: body.includeUnverified ?? false,
  dataDrivenRowId: body.dataDrivenRowId ?? null, startedByUserId: req.auth?.userId ?? null });
if (!out.ok) { res.status(out.status).json({ error: out.error, ...(out.detail ? { detail: out.detail } : {}) }); return; }
res.status(202).json({ run: out.run, jobId: out.jobId, message: "Test execution started" });
```

  Keep the exact `message` string that the handler returns today.
- [ ] **Step 4: Run both test files.** Run `vitest run src/lib/runs/startRun.test.ts src/routes/testpilot.runSelection.test.ts`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Move run start into startPlanRun"`

### Task 3.3: Schedules: pure next-run and the scheduler tick

**Files:**
- Create: `artifacts/api-server/src/lib/schedules/nextRun.ts` and `nextRun.test.ts`
- Create: `artifacts/api-server/src/lib/schedules/scheduler.ts` and `scheduler.test.ts`
- Modify: `artifacts/api-server/src/index.ts`. Start the scheduler only after the `listenFailed` 500 ms grace (the same gate reconciliation uses), and only when `TESTPILOT_SCHEDULER` is not `"0"`.

**Interfaces:**
- Produces:
  - `nextRunAt(rule: ScheduleRule, utcOffsetMinutes: number, after: Date): Date | null`
  - `tick(now: Date): Promise<{ fired: number; reminded: number }>`
  - `startScheduler(): () => void` (returns a stop function)

- [ ] **Step 1: Write the failing test** for `nextRun`

```ts
import { describe, expect, it } from "vitest";
import { nextRunAt } from "./nextRun.js";

const ist = 330; // UTC+5:30
describe("nextRunAt", () => {
  it("once: returns the instant if in the future, else null", () => {
    expect(nextRunAt({ kind: "once", at: "2026-12-20T04:30:00Z" }, ist, new Date("2026-12-11T00:00:00Z"))?.toISOString()).toBe("2026-12-20T04:30:00.000Z");
    expect(nextRunAt({ kind: "once", at: "2026-12-01T00:00:00Z" }, ist, new Date("2026-12-11T00:00:00Z"))).toBeNull();
  });
  it("daily: 10:00 IST is 04:30 UTC, today if still ahead", () => {
    expect(nextRunAt({ kind: "daily", time: "10:00" }, ist, new Date("2026-12-11T03:00:00Z"))?.toISOString()).toBe("2026-12-11T04:30:00.000Z");
  });
  it("daily: tomorrow once today's time passed", () => {
    expect(nextRunAt({ kind: "daily", time: "10:00" }, ist, new Date("2026-12-11T05:00:00Z"))?.toISOString()).toBe("2026-12-12T04:30:00.000Z");
  });
  it("weekly: next listed weekday (2026-12-11 is a Friday)", () => {
    expect(nextRunAt({ kind: "weekly", days: [1], time: "09:00" }, 0, new Date("2026-12-11T12:00:00Z"))?.toISOString()).toBe("2026-12-14T09:00:00.000Z");
  });
  it("weekly with no days never fires", () => {
    expect(nextRunAt({ kind: "weekly", days: [], time: "09:00" }, 0, new Date())).toBeNull();
  });
});
```

- [ ] **Step 2: Run it.** Expected: FAIL.

- [ ] **Step 3: Implement `nextRun.ts`**

```ts
import type { ScheduleRule } from "@workspace/db";

const MIN = 60_000;

export function nextRunAt(rule: ScheduleRule, utcOffsetMinutes: number, after: Date): Date | null {
  if (rule.kind === "once") {
    const at = new Date(rule.at);
    return Number.isNaN(at.getTime()) || at <= after ? null : at;
  }
  const m = /^(\d{2}):(\d{2})$/.exec(rule.time);
  if (!m) return null;
  const [hh, mm] = [Number(m[1]), Number(m[2])];
  const days = rule.kind === "daily" ? [0, 1, 2, 3, 4, 5, 6] : rule.days;
  if (days.length === 0) return null;
  // Work in "local" time by shifting into a UTC-clock that reads as local.
  const local = new Date(after.getTime() + utcOffsetMinutes * MIN);
  for (let d = 0; d <= 7; d++) {
    const c = new Date(Date.UTC(local.getUTCFullYear(), local.getUTCMonth(), local.getUTCDate() + d, hh, mm));
    if (days.includes(c.getUTCDay()) && c > local) return new Date(c.getTime() - utcOffsetMinutes * MIN);
  }
  return null;
}
```

Export `ScheduleRule` from `@workspace/db` through `schema/index.ts` (Task 3.1).

- [ ] **Step 4: Run it.** Expected: PASS (5 tests).

- [ ] **Step 5: Write the failing scheduler test.** Mock `@workspace/db` with one due schedule row, and mock `startPlanRun` and `sendTeamsMessage` (Task 3.4). Assert that:
  - (a) a due row whose update returns a row (the claim succeeded) calls `startPlanRun` once, with the folder's case ids;
  - (b) a row whose claim update returns `[]` (another instance won) does not start a run;
  - (c) a row due in 10 minutes with `remindMinutesBefore: 15` and `reminderSentFor` null sends one reminder and records `reminderSentFor = nextRunAt`.

- [ ] **Step 6: Implement `scheduler.ts`**

```ts
import { and, asc, eq, isNotNull, lte } from "drizzle-orm";
import { db, testSchedulesTable, testFolderCasesTable } from "@workspace/db";
import { nextRunAt } from "./nextRun.js";
import { startPlanRun } from "../runs/startRun.js";
import { sendTeamsMessage, buildScheduleCard } from "../integrations/teamsSend.js";
import { bestEffort } from "../bestEffort.js";
import { logger } from "../logger.js";

const TICK_MS = 60_000;
const REMIND_LOOKAHEAD_MS = 24 * 60 * 60_000;

async function caseIdsFor(s: typeof testSchedulesTable.$inferSelect): Promise<number[] | null> {
  if (s.folderId) {
    const rows = await db.select({ caseId: testFolderCasesTable.caseId }).from(testFolderCasesTable)
      .where(eq(testFolderCasesTable.folderId, s.folderId)).orderBy(asc(testFolderCasesTable.position));
    return rows.map((r) => r.caseId);
  }
  return s.caseIds ?? null; // null = whole plan
}

export async function tick(now: Date): Promise<{ fired: number; reminded: number }> {
  let fired = 0, reminded = 0;
  // Reminders: due within the look-ahead, not yet reminded for this occurrence.
  const soon = await db.select().from(testSchedulesTable).where(and(
    eq(testSchedulesTable.enabled, true), isNotNull(testSchedulesTable.remindMinutesBefore),
    lte(testSchedulesTable.nextRunAt, new Date(now.getTime() + REMIND_LOOKAHEAD_MS))));
  for (const s of soon) {
    if (!s.nextRunAt || s.remindMinutesBefore == null) continue;
    const remindAt = s.nextRunAt.getTime() - s.remindMinutesBefore * 60_000;
    if (now.getTime() < remindAt || s.reminderSentFor?.getTime() === s.nextRunAt.getTime()) continue;
    const [claimed] = await db.update(testSchedulesTable).set({ reminderSentFor: s.nextRunAt })
      .where(and(eq(testSchedulesTable.id, s.id), eq(testSchedulesTable.nextRunAt, s.nextRunAt))).returning();
    if (!claimed) continue;
    await bestEffort("schedule reminder", () => sendTeamsMessage(s.teamsConnectionId, buildScheduleCard({ kind: "reminder", name: s.name, at: s.nextRunAt! })));
    reminded++;
  }
  // Runs: claim by moving next_run_at forward; only the instance whose UPDATE matches the old value fires.
  const due = await db.select().from(testSchedulesTable).where(and(eq(testSchedulesTable.enabled, true), lte(testSchedulesTable.nextRunAt, now)));
  for (const s of due) {
    const next = nextRunAt(s.rule, s.utcOffsetMinutes, now);
    const [claimed] = await db.update(testSchedulesTable)
      .set({ nextRunAt: next, enabled: next !== null })
      .where(and(eq(testSchedulesTable.id, s.id), eq(testSchedulesTable.nextRunAt, s.nextRunAt!))).returning();
    if (!claimed) continue;
    const out = await startPlanRun({ projectId: s.projectId, planId: s.planId, caseIds: await caseIdsFor(s), startedByUserId: s.createdByUserId });
    await bestEffort("schedule result", () => db.update(testSchedulesTable)
      .set(out.ok ? { lastRunId: out.run.id, lastError: null } : { lastError: out.error })
      .where(eq(testSchedulesTable.id, s.id)));
    if (!out.ok) logger.warn({ scheduleId: s.id, error: out.error }, "scheduled run refused");
    fired++;
  }
  return { fired, reminded };
}

export function startScheduler(): () => void {
  const timer = setInterval(() => { tick(new Date()).catch((err) => logger.error({ err }, "scheduler tick failed")); }, TICK_MS);
  timer.unref();
  return () => clearInterval(timer);
}
```

- [ ] **Step 7: Wire it in `index.ts`.** After the grace period, where reconciliation runs only for the winning instance, add:

```ts
if (process.env.TESTPILOT_SCHEDULER !== "0") startScheduler();
```

- [ ] **Step 8: Run the tests.** Run `vitest run src/lib/schedules` and `pnpm run typecheck`. Expected: PASS.
- [ ] **Step 9: Commit** `git commit -m "Run scheduled Test Lab runs and send reminders"`

**Production note for the hand-over:** `ops/deploy.sh` skips a deploy while any `agent_jobs` row is running. A scheduled run therefore delays a deploy, which is the same as a manual run today.

### Task 3.4: A reusable Teams sender, plus run-finished messages

**Files:**
- Create: `artifacts/api-server/src/lib/integrations/teamsSend.ts`
- Modify: `artifacts/api-server/src/routes/teams.ts:187-230`. The `/test` handler calls `sendTeamsMessage(id, buildTestCard(...))`.
- Modify: `artifacts/api-server/src/lib/agents/orchestrator.ts`. After the completed-run block (`:6621-6628`), next to post-run learning (`:6630`), send a run-finished card when the run came from a schedule.
- Test: `artifacts/api-server/src/lib/integrations/teamsSend.test.ts`. The existing `routes/teams` tests must still pass.

**Interfaces:**
- Produces:
  - `sendTeamsMessage(connectionId: number | null, card: AdaptiveCard): Promise<{ sent: boolean; reason?: string }>`. `null` means the default connection; when there is no connection it returns `{sent:false, reason:"no_connection"}`, never throws.
  - `buildScheduleCard(i: { kind: "reminder"; name: string; at: Date } | { kind: "finished"; name: string; runId: number; passed: number; failed: number; blocked: number; url: string }): AdaptiveCard`

- [ ] **Step 1: Write the failing test.** Mock `@workspace/db` to return one connection, mock `decryptPassword` to return `https://acme.webhook.office.com/x`, and stub `fetch`. Assert that:
  - (a) one POST goes to that URL, and its body contains the schedule name;
  - (b) with no rows, it returns `{sent:false, reason:"no_connection"}` and makes no fetch.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement.** Move the decrypt, `assertSafeTeamsWebhookUrl`, `wrapCard` and fetch-with-15 s-abort code from `teams.ts:198-230` into `sendTeamsMessage` unchanged.
  - Select by id, or else the row with `isDefault=true`.
  - Write `buildScheduleCard` next to `buildTestCard` in `teamsCard.ts`, using the same AdaptiveCard shape: title, one fact list, and one `Action.OpenUrl` for "finished".
- [ ] **Step 4: Add the "finished" message.** Add a nullable `scheduleId integer` column to `test_runs`: Drizzle column `scheduleId: integer("schedule_id")` plus `ALTER TABLE test_runs ADD COLUMN IF NOT EXISTS schedule_id integer;` in `0083_test_runs_schedule.sql`.
  - `startPlanRun` accepts `scheduleId?: number` and stores it.
  - After the run completes in the orchestrator:

```ts
if (completedRun?.scheduleId) {
  await bestEffort("schedule finished card", async () => {
    const [s] = await db.select().from(testSchedulesTable).where(eq(testSchedulesTable.id, completedRun.scheduleId!));
    if (s) await sendTeamsMessage(s.teamsConnectionId, buildScheduleCard({ kind: "finished", name: s.name, runId,
      passed: completedRun.passed, failed: completedRun.failed, blocked: completedRun.blocked, url: `${APP_URL}/projects/${projectId}/runs/${runId}` }));
  });
}
```

  Take `APP_URL` from `lib/auth/mailer.ts:23`. In `scheduler.ts`, pass `scheduleId: s.id` to `startPlanRun`.
- [ ] **Step 5: Run the tests.** Run `vitest run src/lib/integrations src/routes/teams` and the orchestrator tests (`vitest run src/lib/agents/orchestrator`). Expected: PASS.
- [ ] **Step 6: Commit** `git commit -m "Send Teams reminders and run results for schedules"`

### Task 3.5: Test Lab routes and page

**Files:**
- Create: `artifacts/api-server/src/routes/testLab.ts`
- Modify: `routes/index.ts` (mount it), `lib/auth/policy.ts` (rules), and `lib/api-spec/openapi.yaml` (paths), then run codegen.
- Test: `artifacts/api-server/src/routes/testLab.test.ts`
- Create: `artifacts/testpilot/src/pages/test-lab.tsx` and `test-lab.test.tsx`
- Modify: `artifacts/testpilot/src/App.tsx`. Add `<Route path="/projects/:id/test-lab" component={TestLab} />` in the project subtree next to `runs` (`:169`).

**Routes (OpenAPI operationIds in brackets):**

| Method and path | Capability | Body → response |
|---|---|---|
| `GET /projects/:id/test-folders` [listTestFolders] | view | → `{folders:[{id,parentId,name,caseIds:number[]}]}` |
| `POST /projects/:id/test-folders` [createTestFolder] | edit_cases | `{name, parentId?}` → 201 folder |
| `PATCH /projects/:id/test-folders/:folderId` [updateTestFolder] | edit_cases | `{name?, parentId?}` |
| `DELETE /projects/:id/test-folders/:folderId` [deleteTestFolder] | edit_cases | → 204; cases are not deleted |
| `PUT /projects/:id/test-folders/:folderId/cases` [setTestFolderCases] | edit_cases | `{caseIds:number[]}` → replaces membership in this order |
| `POST /projects/:id/test-folders/:folderId/run` [runTestFolder] | execute | `{autoHeal?}` → 202 `{run, jobId}` via `startPlanRun` |
| `GET /projects/:id/test-schedules` [listTestSchedules] | view | → `{schedules:[...]}` |
| `POST /projects/:id/test-schedules` [createTestSchedule] | execute | `{name, folderId?|caseIds?, rule, utcOffsetMinutes, remindMinutesBefore?, teamsConnectionId?}` → 201; `nextRunAt` computed with `nextRunAt()`; 400 if null |
| `PATCH /projects/:id/test-schedules/:sid` [updateTestSchedule] | execute | same fields plus `enabled`; recompute `nextRunAt` |
| `DELETE /projects/:id/test-schedules/:sid` [deleteTestSchedule] | execute | → 204 |

- [ ] **Step 1: Add the policy rules.** Add them above `:243`, one per method group, following the existing `PROJ` pattern:

```ts
  { methods: GET, pattern: R(`^${PROJ}/test-(folders|schedules)`), capability: "view", scope: "project" },
  { methods: WRITE, pattern: R(`^${PROJ}/test-folders/\\d+/run$`), capability: "execute", scope: "project" },
  { methods: WRITE, pattern: R(`^${PROJ}/test-schedules`), capability: "execute", scope: "project" },
  { methods: WRITE, pattern: R(`^${PROJ}/test-folders`), capability: "edit_cases", scope: "project" },
```

- [ ] **Step 2: Write the failing route tests.** Use the `testpilot.explore.test.ts` mock pattern (`makeSelectChain`/`makeInsertChain`) and cover:
  - creating a folder returns 201;
  - `PUT cases` with a case from another project gives 400 `"case 999 is not in this project"`. Check cases through `test_plans.projectId`, as `defects.ts:107-118` does.
  - `POST run` on an empty folder gives 400 `"folder has no cases"`;
  - `POST run` calls the mocked `startPlanRun` with the folder's case ids in position order;
  - `POST schedule` with weekly `days: []` gives 400 `"schedule never fires"`.
- [ ] **Step 3: Run it.** Expected: FAIL.
- [ ] **Step 4: Implement `routes/testLab.ts`.** Each handler is about 15 lines. Use the `resolveProject` / `serialize` helper style from `routes/defects.ts:39-51`. The folder run is:

```ts
router.post("/projects/:id/test-folders/:folderId/run", async (req, res): Promise<void> => {
  const projectId = Number(req.params.id); const folderId = Number(req.params.folderId);
  const [folder] = await db.select().from(testFoldersTable).where(and(eq(testFoldersTable.id, folderId), eq(testFoldersTable.projectId, projectId)));
  if (!folder) { res.status(404).json({ error: "Folder not found" }); return; }
  const cases = await db.select({ caseId: testFolderCasesTable.caseId }).from(testFolderCasesTable)
    .where(eq(testFolderCasesTable.folderId, folderId)).orderBy(asc(testFolderCasesTable.position));
  if (cases.length === 0) { res.status(400).json({ error: "folder has no cases" }); return; }
  const out = await startPlanRun({ projectId, caseIds: cases.map((c) => c.caseId), autoHeal: req.body?.autoHeal === true, startedByUserId: req.auth?.userId ?? null });
  if (!out.ok) { res.status(out.status).json({ error: out.error, detail: out.detail }); return; }
  res.status(202).json({ run: out.run, jobId: out.jobId });
});
```

- [ ] **Step 5: Add OpenAPI paths and run codegen.** Add the 10 paths to `openapi.yaml` (copy the `listDefects`/`fileDefect` style at `:799-876`), then run `pnpm --filter @workspace/api-spec run codegen`.
- [ ] **Step 6: Build `pages/test-lab.tsx`.** Three columns on desktop, stacked on a phone:
  1. **Folder tree** (`useListTestFolders`): new folder, rename, delete.
  2. **Cases.** The plan's cases come from the existing cases hook used by `pages/test-cases.tsx`. Show checkboxes, ref, title, priority, last status, and a `V2` badge when `externalKey` is set. Filter by folder. Actions:
     - "Run selected", which calls the existing `POST /projects/:id/runs` with `caseIds`;
     - "Run folder";
     - "Add to folder".
  3. **Schedules** (`useListTestSchedules`):
     - a form with name, target (folder or current selection), rule (once with a date-time, daily with a time, weekly with day chips and a time), reminder minutes, and a Teams connection (from the existing integrations hook);
     - `utcOffsetMinutes = -new Date().getTimezoneOffset()`;
     - the list shows next run, last run link and last error, with an enable toggle.

  Below the columns, a **History** strip reuses `RunsHistory` from `pages/runs.tsx`. Each row links to `run-detail.tsx`, which already shows per-step status, durations, screenshots, video, recordings and `evidence.zip`. Add a **suite time** line: the sum of `durationMs` over the run's results, shown in the run header.
- [ ] **Step 7: Write a frontend test** (`test-lab.test.tsx`, following the `use-cases.test.tsx` mock style):
  - selecting two cases and pressing "Run selected" POSTs `caseIds: [a, b]`;
  - a weekly schedule with no days shows "Choose at least one day" and does not submit.
- [ ] **Step 8: Run all tests.** Run the api-server tests, the testpilot tests and `pnpm run typecheck`. Expected: PASS.
- [ ] **Step 9: Commit** `git commit -m "Add Test Lab: folders, folder runs and schedules"`

### Task 3.6: Compare runs by case, not by title

`/projects/:id/runs/compare` (`testpilot.ts:2812`) matches results by **case title**. Two cases with the same title, which is common for BRD variants, collide.

**Files:**
- Modify: `artifacts/api-server/src/routes/testpilot.ts:2812-2880`
- Test: add to the existing compare test, or create `routes/testpilot.compare.test.ts`

- [ ] **Step 1: Write the failing test.** Two results with the same `caseTitle` but different `caseId`, one failing in the current run only, must report exactly one regression.
- [ ] **Step 2: Run it.** Expected: FAIL (two cases merge into one).
- [ ] **Step 3: Change the matching key** from `caseTitle` to `caseId`. Fall back to the title only when `caseId` is missing; keep the response shape the same.
- [ ] **Step 4: Run it.** Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Compare runs by case id"`

### Task 3.7: Stage 3 hand-over to testing

- [ ] Write `docs/testing/brd-v3-stage-3.md` with these scenarios:
  1. Folders: create, rename, nest, delete. Deleting a folder keeps its cases.
  2. Run one case, three selected cases and a folder. Each run shows only those cases.
  3. Step view: Passed / Failed / Not executed (skipped). Time per step, per case and for the suite.
  4. Schedule once in 5 minutes with a 2-minute reminder: the Teams reminder arrives, the run starts, and the "finished" card links to the run.
  5. Daily and weekly schedules show the correct next time in local time.
  6. Disable a schedule: it does not fire.
  7. Two api-server instances (the `:8090` and `:8095` dev pattern): a schedule fires **once**.
  8. History: compare two runs and see regressions and fixes by case.
  9. Evidence: screenshots and video for both passed and failed cases; `evidence.zip` downloads.
  10. Roles: a BA can make folders but cannot run (`execute`); a Tester can do both.

---

# STAGE 4 — Defects created automatically (TZV3-10)

**Delivered to testing:** every failed case in a finished run has an open defect. A case that fails again updates the same defect. A fixed defect reopens when its case fails again. Optionally, defects are also pushed to Jira.

### Task 4.1: Move defect filing into a library function

**Files:**
- Create: `artifacts/api-server/src/lib/defects/fileDefect.ts` and `fileDefect.test.ts`
- Modify: `artifacts/api-server/src/routes/defects.ts:96-181`. The POST handler calls `fileOrRefreshDefect`.
- Modify: `lib/db/src/schema/defects.ts`. Add `createdVia text not null default 'manual'` (`manual|auto`), and update the docstring at `:15-18` (decision D5).
- Create: `lib/db/drizzle/0084_defects_created_via.sql`

**Interfaces:**
- Produces:
  - `decideDefectAction(existing: { status: string } | null): "insert" | "reopen" | "touch"`
  - `fileOrRefreshDefect(i: { projectId: number; caseId: number; runId: number | null; title: string; errorTrace: string | null; createdByUserId: number | null; createdVia: "manual" | "auto" }): Promise<{ defect: DefectRow; created: boolean; reopened: boolean }>`

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from "vitest";
import { decideDefectAction } from "./fileDefect.js";

describe("decideDefectAction", () => {
  it("inserts when there is no defect for the case", () => expect(decideDefectAction(null)).toBe("insert"));
  it("reopens a fixed defect", () => expect(decideDefectAction({ status: "fixed" })).toBe("reopen"));
  it("only moves last-seen on open, triaged or won't-fix", () => {
    for (const status of ["open", "triaged", "wont_fix"]) expect(decideDefectAction({ status })).toBe("touch");
  });
});
```

- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement.** Move the select, reopen and insert logic from `defects.ts:137-180` into `fileOrRefreshDefect`, switching on `decideDefectAction`. The route keeps its 200/201 split by checking `created`. Write `createdVia` on insert.
- [ ] **Step 4: Migrate.** Write `ALTER TABLE defects ADD COLUMN IF NOT EXISTS created_via text NOT NULL DEFAULT 'manual';`, then run `push`.
- [ ] **Step 5: Run the tests.** Run `vitest run src/lib/defects src/routes/defects.test.ts`. Expected: PASS.
- [ ] **Step 6: Commit** `git commit -m "Move defect filing into fileOrRefreshDefect"`

### Task 4.2: File defects when a run finishes

**Files:**
- Create: `artifacts/api-server/src/lib/defects/autoDefects.ts` and `autoDefects.test.ts`
- Modify: `artifacts/api-server/src/routes/testpilot.ts:~604`. Add `autoDefects` to the `testConfig` zod schema, next to `brdV2Enabled`:

```ts
  // Automatic defects for failed cases (TZV3-10). Default on.
  autoDefects: z.object({ enabled: z.boolean().optional(), includeBlocked: z.boolean().optional() }).strict().optional(),
```

- Modify: `artifacts/api-server/src/lib/agents/orchestrator.ts`. Hook after the completed-run block (`:6621-6628`), inside the same try/catch as post-run learning.

**Interfaces:**
- Produces: `autoFileDefectsForRun(projectId: number, runId: number, cfg?: { enabled?: boolean; includeBlocked?: boolean }): Promise<{ created: number; reopened: number; touched: number }>`

- [ ] **Step 1: Write the failing test.** Mock `@workspace/db` so `test_results` holds three rows: one `failed`, one `blocked` with `blockerCode: "missing_test_data"`, and one `passed`. Mock `fileOrRefreshDefect`. Assert that:
  - (a) by default only the failed case is filed, with `createdVia: "auto"` and `createdByUserId: null`;
  - (b) with `includeBlocked: true`, the blocked case is filed too, **except** `missing_test_data`, which is a data gap, not a product defect;
  - (c) with `enabled: false`, nothing is filed.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement**

```ts
import { and, eq, inArray } from "drizzle-orm";
import { db, testResultsTable } from "@workspace/db";
import { fileOrRefreshDefect } from "./fileDefect.js";

const NOT_A_PRODUCT_DEFECT = new Set(["missing_test_data"]);

export async function autoFileDefectsForRun(projectId: number, runId: number, cfg: { enabled?: boolean; includeBlocked?: boolean } = {}) {
  const out = { created: 0, reopened: 0, touched: 0 };
  if (cfg.enabled === false) return out;
  const statuses = cfg.includeBlocked ? ["failed", "blocked"] : ["failed"];
  const rows = await db.select({ caseId: testResultsTable.caseId, caseTitle: testResultsTable.caseTitle, status: testResultsTable.status,
    errorTrace: testResultsTable.errorTrace, blockerCode: testResultsTable.blockerCode })
    .from(testResultsTable).where(and(eq(testResultsTable.runId, runId), inArray(testResultsTable.status, statuses)));
  for (const r of rows) {
    if (r.blockerCode && NOT_A_PRODUCT_DEFECT.has(r.blockerCode)) continue;
    const res = await fileOrRefreshDefect({ projectId, caseId: r.caseId, runId, title: r.caseTitle, errorTrace: r.errorTrace,
      createdByUserId: null, createdVia: "auto" });
    if (res.created) out.created++; else if (res.reopened) out.reopened++; else out.touched++;
  }
  return out;
}
```

- [ ] **Step 4: Hook it into the orchestrator.** After the completed run (skip when the run was cancelled, as the surrounding code already does):

```ts
await bestEffort("auto defects", async () => {
  const cfg = (project.testConfig as { autoDefects?: { enabled?: boolean; includeBlocked?: boolean } } | null)?.autoDefects;
  const d = await autoFileDefectsForRun(projectId, runId, cfg);
  if (d.created + d.reopened > 0) emit(jobId, { type: "phase.info", phase: "defects", message: `${d.created} new, ${d.reopened} reopened defects` } as SseEvent);
});
```

  Use the project row variable already in scope in `runTestExecution`. Check that `SseEvent` (`sseBus.ts:8`) has an info-style event; if it does not, use `phase.warning`, which the job already emits for `missing_test_data`.
- [ ] **Step 5: Run the tests.** Run `vitest run src/lib/defects` and the orchestrator tests. Expected: PASS.
- [ ] **Step 6: Commit** `git commit -m "File defects automatically for failed cases"`

### Task 4.3: Show automatic defects clearly

**Files:**
- Modify: `openapi.yaml`. Add `createdVia: { type: string, enum: [manual, auto] }` to the Defect schema near `:799`. Then run codegen.
- Modify: `routes/defects.ts` `serialize` (`:51`). Include `createdVia`.
- Modify: `artifacts/testpilot/src/pages/defects.tsx`.
  - Show an "Auto" badge.
  - Add a filter: All / Auto / Manual.
  - Change the empty state at `:215` to: "Defects are filed automatically when a test fails. You can also file one from a run's results."
- Test: add a frontend test `pages/defects.test.tsx` (none exists today). Mock `useListDefects` with one auto and one manual defect; the Auto filter shows one.

- [ ] **Step 1:** Write the frontend test. Expected: FAIL.
- [ ] **Step 2:** Implement the badge and filter. Run codegen, then the test. Expected: PASS.
- [ ] **Step 3: Commit** `git commit -m "Mark automatic defects on the Defects page"`

### Task 4.4: Optional automatic push to Jira

The ticket leaves open whether defects live in TestoriumZ or in Jira. This switch supports both and reuses the existing export path.

**Files:**
- Modify: the `testConfig.autoDefects` zod. Add `pushToJira: z.boolean().optional()`.
- Modify: `lib/defects/autoDefects.ts`. When `pushToJira` is on and a Jira defect config exists for the project (`jiraDefectExportConfigsTable`, `integrations.ts:177`), start the same job that `POST /runs/:id/jira/defects/push` (`jiraDefectExport.ts:314`) starts.
  - Move that route's body into `startDefectPush(runId, projectId, userId|null)` in `lib/jira/startDefectPush.ts`, and call it from both places.
- Test: `lib/jira/startDefectPush.test.ts`. With no config it returns `{started:false, reason:"not_configured"}`; with a config it calls `launchJob` once.

- [ ] Steps: write the test (FAIL) → move the route body into the function (the route test still passes) → call it from `autoFileDefectsForRun` → PASS → commit `git commit -m "Optionally push automatic defects to Jira"`.

### Task 4.5: Stage 4 hand-over to testing

- [ ] Write `docs/testing/brd-v3-stage-4.md` with these scenarios:
  1. A failed case gives one open "Auto" defect with the error trace.
  2. The same case fails again: still one defect, and "last seen" moves to the new run.
  3. Mark it fixed and the case fails again: the defect reopens.
  4. Won't fix stays closed.
  5. A missing-test-data block files no defect.
  6. Turn `autoDefects.enabled` off: nothing is filed.
  7. With `pushToJira` on and a Jira config: issues are created and grouped by root cause, with screenshots attached.
  8. A User sees defects but cannot change them.

---

# STAGE 5 — Reports and dashboard (TZV3-11, Dashboard)

**Delivered to testing:**
- A Reports page with execution reports (Word, JUnit, analytics, evidence zip), a defect report (Excel/CSV) and the chain export from 1.3.
- A live-runs panel on the project dashboard.

### Task 5.1: Defect report export

**Files:**
- Create: `artifacts/api-server/src/routes/reports.ts`, mount it in `routes/index.ts`, and add the policy rule `GET ^${PROJ}/reports/` → `view`.
- Create: `artifacts/api-server/src/lib/reports/defectReport.ts` and `defectReport.test.ts`
- Modify: `openapi.yaml` (`exportDefectReport`), then run codegen.

**Interfaces:**
- Produces:
  - `GET /projects/:id/reports/defects?format=xlsx|csv&status=open|all`
  - `defectSheets(rows: DefectReportRow[]): SheetSpec[]` (pure)
  - `type DefectReportRow = { id: number; caseRef: string | null; title: string; status: string; createdVia: string; assignee: string | null; firstRunId: number | null; lastSeenRunId: number | null; createdAt: Date; resolvedAt: Date | null; errorFirstLine: string }`

- [ ] **Step 1: Write the failing test.** `defectSheets` returns two sheets:
  - "Defects": one row per defect, with dates as ISO dates;
  - "Summary": counts by status, and by created-via.

  Cells that start with `=`, `+`, `-` or `@` are prefixed with `'`, the same guard Python uses in `review_api.py:737`.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Load the rows by joining `defects` → `test_cases` (ref) → `users` (assignee name). Take the first line of `errorTrace`.
  - For xlsx use `buildWorkbook`. For csv, write the "Defects" sheet with a UTF-8 BOM, following `rowsToCsv` in `testpilot/src/lib/run-export.ts:214`.
- [ ] **Step 4: Run it.** Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Add the defect report export"`

### Task 5.2: Reports page

**Files:**
- Create: `artifacts/testpilot/src/pages/reports.tsx` and `reports.test.tsx`
- Modify: `App.tsx`. Add `/projects/:id/reports`.

The page has three sections. All of them link to endpoints that already exist, except the defect report from 5.1:
1. **Test execution reports.** A table of recent runs from the runs hook used by `runs.tsx`. Each row has download links:
   - `GET /runs/:id/report.docx` (with the `screenshots` option select)
   - `/runs/:id/junit.xml`
   - `/runs/:id/export/analytics?format=markdown`
   - `/runs/:id/evidence.zip`

   Above the table is a trend chart from `GET /projects/:id/runs/trends`.
2. **Defect reports.** Buttons for "Open defects (Excel)", "All defects (Excel)" and "CSV" (Task 5.1), and the counts by status.
3. **Requirements traceability.** The "Full chain (Excel / Word)" links from Task 1.3, shown when BRD v2 is on and set ids exist (take the latest sets from the BRD v2 run endpoints already used by `brd-v2-workbench.tsx`).

- [ ] Steps:
  1. Write the test: rendering with two mocked runs shows 4 download links per run, and the defect buttons point at `/reports/defects?format=xlsx&status=open`. It fails.
  2. Build the page.
  3. The test passes.
  4. Commit `git commit -m "Add the Reports page"`.

### Task 5.3: Live runs on the project dashboard

**Files:**
- Modify: `artifacts/testpilot/src/pages/project-overview.tsx`. Add a "Running now" card.
- Test: `artifacts/testpilot/src/pages/project-overview.liveRuns.test.tsx`

- [ ] **Step 1: Write the failing test.** Mock `useJobsOverview` (the `/jobs/recent` hook the global dashboard uses, which polls every 5 s) with jobs from projects 7 and 8. Rendering project 7 shows only project 7's running job, with its phase and progress, and a link to `/projects/7/runs/<runId>`.
- [ ] **Step 2: Implement.** Reuse `useJobsOverview(20)` and filter client-side by `projectId` and `status in (queued, running)`. Show type, phase, a progress bar and the start time. Below it, show the existing recent-runs list as "Execution history". The overview page already shows recent results; link "All runs" to `/projects/:id/runs`.
- [ ] **Step 3: Run it.** Expected: PASS. Commit `git commit -m "Show live runs on the project dashboard"`.

### Task 5.4: Stage 5 hand-over to testing

- [ ] Write `docs/testing/brd-v3-stage-5.md` with these scenarios:
  1. Each execution report downloads and opens: Word, JUnit (imports into a CI viewer), analytics markdown, evidence zip.
  2. The defect Excel file shows the right counts and the Summary sheet matches the Defects page.
  3. A cell starting with "=" is not run as a formula.
  4. Start a run: it appears under "Running now" within 5 seconds and leaves when it finishes.
  5. The chain export matches the BRD v2 screens.

---

# STAGE 6 — Gap analysis: test execution vs BRD

**Delivered to testing:** a new "Execution vs BRD" tab on Gap Analysis. Every acceptance criterion shows one of four verdicts:
- **Not covered:** no approved test case.
- **Not run:** cases exist in Node, but there is no result.
- **Failing:** the latest result failed or was blocked.
- **Passing.**

There are counts per use case and per requirement.

### Task 6.1: Pure verdict builder

**Files:**
- Create: `artifacts/api-server/src/lib/brdV2/executionGap.ts` and `executionGap.test.ts`

**Interfaces:**
- Consumes: Python `GET /ac-sets/{id}/test-cases` groups `[{criterion_id, criterion_ref, then, cases:[{id, ref, status}]}]`, and Node cases with `externalTrace.caseId` plus each one's latest result status.
- Produces:
  - `buildExecutionGap(groups: PyGroup[], nodeCases: NodeCase[]): GapRow[]`
  - `type GapRow = { criterionRef: string; then: string; verdict: "not_covered" | "not_run" | "failing" | "passing"; cases: { ref: string; inNode: boolean; lastStatus: string | null }[] }`
  - `type NodeCase = { pyCaseId: string; lastStatus: string | null }`

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from "vitest";
import { buildExecutionGap } from "./executionGap.js";

const g = (ref: string, cases: { id: string; ref: string; status: string }[]) => ({ criterion_id: ref, criterion_ref: ref, then: "x", cases });

describe("buildExecutionGap", () => {
  it("not covered when no approved case", () => {
    expect(buildExecutionGap([g("AC1", [{ id: "a", ref: "TC1", status: "draft" }])], [])[0].verdict).toBe("not_covered");
  });
  it("not run when approved but no result", () => {
    expect(buildExecutionGap([g("AC1", [{ id: "a", ref: "TC1", status: "approved" }])], [{ pyCaseId: "a", lastStatus: null }])[0].verdict).toBe("not_run");
  });
  it("failing when any delivered case last failed or was blocked", () => {
    const rows = buildExecutionGap([g("AC1", [{ id: "a", ref: "TC1", status: "approved" }, { id: "b", ref: "TC2", status: "approved" }])],
      [{ pyCaseId: "a", lastStatus: "passed" }, { pyCaseId: "b", lastStatus: "blocked" }]);
    expect(rows[0].verdict).toBe("failing");
  });
  it("passing only when every approved case passed (healed counts as passed)", () => {
    const rows = buildExecutionGap([g("AC1", [{ id: "a", ref: "TC1", status: "approved" }])], [{ pyCaseId: "a", lastStatus: "healed" }]);
    expect(rows[0].verdict).toBe("passing");
  });
  it("approved but never sent to Node counts as not run, with inNode false", () => {
    const rows = buildExecutionGap([g("AC1", [{ id: "a", ref: "TC1", status: "approved" }])], []);
    expect(rows[0]).toMatchObject({ verdict: "not_run", cases: [{ ref: "TC1", inNode: false, lastStatus: null }] });
  });
});
```

- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement**

```ts
export interface PyGroup { criterion_id: string; criterion_ref: string; then: string; cases: { id: string; ref: string; status: string }[] }
export interface NodeCase { pyCaseId: string; lastStatus: string | null }
export type Verdict = "not_covered" | "not_run" | "failing" | "passing";
export interface GapRow { criterionRef: string; then: string; verdict: Verdict; cases: { ref: string; inNode: boolean; lastStatus: string | null }[] }

const PASS = new Set(["passed", "healed"]);

export function buildExecutionGap(groups: PyGroup[], nodeCases: NodeCase[]): GapRow[] {
  const byPy = new Map(nodeCases.map((n) => [n.pyCaseId, n]));
  return groups.map((grp) => {
    const approved = grp.cases.filter((c) => c.status === "approved");
    const cases = approved.map((c) => {
      const n = byPy.get(c.id);
      return { ref: c.ref, inNode: Boolean(n), lastStatus: n?.lastStatus ?? null };
    });
    let verdict: Verdict;
    if (approved.length === 0) verdict = "not_covered";
    else if (cases.some((c) => c.lastStatus && !PASS.has(c.lastStatus))) verdict = "failing";
    else if (cases.some((c) => c.lastStatus === null)) verdict = "not_run";
    else verdict = "passing";
    return { criterionRef: grp.criterion_ref, then: grp.then, verdict, cases };
  });
}
```

- [ ] **Step 4: Run it.** Expected: PASS (5 tests).
- [ ] **Step 5: Commit** `git commit -m "Build execution-vs-BRD verdicts per criterion"`

### Task 6.2: Route and Gap Analysis tab

**Files:**
- Modify: `artifacts/api-server/src/routes/brdV2Native.ts`. Add `GET /projects/:id/gap/execution-vs-brd?acs=<uuid>`. The existing v2 GET rule covers its policy.
- Test: `artifacts/api-server/src/routes/brdV2Native.gap.test.ts`
- Modify: `artifacts/testpilot/src/pages/gap-analysis.tsx`. Add tabs: "Document vs app" (today's view) and "Execution vs BRD" (new).

- [ ] **Step 1: Write the failing route test.** Mock `callPython` to return the groups, and mock the DB:
  - (a) Node cases with `externalTrace->>'caseId'`;
  - (b) each one's latest `test_results.status`, found with `DISTINCT ON (case_id) … ORDER BY case_id, id DESC` over runs of this project.

  Expect a JSON body with `rows` and `totals`: `{not_covered, not_run, failing, passing}`.
- [ ] **Step 2: Implement.** Query the latest result per case with one SQL statement through Drizzle's `sql` (scoped to this project's plans). Map the rows to `NodeCase`, then call `buildExecutionGap`.
- [ ] **Step 3: Build the tab.**
  - Four totals at the top, each one a filter.
  - Then a table of criteria: ref, Then text, verdict chip, and case refs with their last status. Each case links to the run detail of its latest result.
  - An empty state when BRD v2 is off: "Turn on BRD v2 to compare test results with the document."
- [ ] **Step 4: Run all tests.** Run the api-server and testpilot tests and `pnpm run typecheck`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Add execution vs BRD gap analysis"`
- [ ] **Step 6:** Write `docs/testing/brd-v3-stage-6.md` with these scenarios:
  1. A criterion with no approved case shows "Not covered".
  2. After sending to Test Plan but before a run, it shows "Not run".
  3. After a run with one failure, the criterion shows "Failing" and links to the run.
  4. When every case passes, it shows "Passing".
  5. The totals match the rows.

---

# STAGE 7 — Seven workspace modules and role-based visibility (TZV3-1)

**Delivered to testing:** the project sidebar shows exactly Dashboard, Requirements, Test Plan, Test Lab, Defects, Reports and Gap Analysis. BAs, Product people and Testers see only these. Admin also sees an "Advanced" group (the old BRD, exploration, graph, memory, fixtures and settings) plus the global Integrations, System and Users pages.

This stage can be built in parallel with Stages 3–6. Ship it after them so every module has a page.

### Task 7.1: Pure navigation builder

**Files:**
- Create: `artifacts/testpilot/src/components/project-nav.ts` and `project-nav.test.ts`

**Interfaces:**
- Produces:
  - `buildProjectNav(i: { projectId: string; location: string; role: "admin" | "BA" | "tester" | "user"; can: (c: string) => boolean; brdV2Enabled: boolean }): NavGroup[]`
  - `type NavGroup = { key: string; label: string; items: { key: string; href: string; label: string; active: boolean }[] }`

| Module | Items (href under `/projects/:id`) | Shown when |
|---|---|---|
| Dashboard | Overview `` (the bare project URL) | always |
| Requirements | `/v2-brd` if `brdV2Enabled`, else `/use-cases` | always |
| Test Plan | Test cases `/test-cases`; Test data `/test-data`; Data-driven runs `/data-driven-runs` | always |
| Test Lab | Test Lab `/test-lab`; Runs `/runs`; Results `/results`; Target login `/auth-setup` | Target login only with `can("manage_credentials")` |
| Defects | `/defects` | always |
| Reports | `/reports` | always |
| Gap Analysis | `/gap-analysis` | always |
| Advanced (admin only) | Hub `/hub`, Exploration `/explore`, Exploration map `/exploration`, Graph `/graph`, Old BRD `/brd`, Plan `/plan`, Memory `/memory`, Review `/review`, Fixtures `/fixtures`, Settings `/config`, Project settings `/settings` | `role === "admin"` |

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from "vitest";
import { buildProjectNav } from "./project-nav";

const can = (caps: string[]) => (c: string) => caps.includes(c);
const labels = (role: any, caps: string[], brdV2Enabled = true) =>
  buildProjectNav({ projectId: "7", location: "/projects/7", role, can: can(caps), brdV2Enabled }).map((g) => g.label);

describe("buildProjectNav", () => {
  const SEVEN = ["Dashboard", "Requirements", "Test Plan", "Test Lab", "Defects", "Reports", "Gap Analysis"];
  it("BA, tester and user see exactly the seven modules", () => {
    expect(labels("BA", ["view", "manage_requirements"])).toEqual(SEVEN);
    expect(labels("tester", ["view", "execute", "manage_credentials"])).toEqual(SEVEN);
    expect(labels("user", ["view"])).toEqual(SEVEN);
  });
  it("admin also gets Advanced", () => {
    expect(labels("admin", ["view"])).toEqual([...SEVEN, "Advanced"]);
  });
  it("Requirements points at BRD v2 when enabled, else the Node use cases page", () => {
    const req = (on: boolean) => buildProjectNav({ projectId: "7", location: "", role: "BA", can: can(["view"]), brdV2Enabled: on })
      .find((g) => g.key === "requirements")!.items[0].href;
    expect(req(true)).toBe("/projects/7/v2-brd");
    expect(req(false)).toBe("/projects/7/use-cases");
  });
  it("Target login only with manage_credentials", () => {
    const lab = (caps: string[]) => buildProjectNav({ projectId: "7", location: "", role: "tester", can: can(caps), brdV2Enabled: true })
      .find((g) => g.key === "test-lab")!.items.map((i) => i.key);
    expect(lab(["view"])).not.toContain("auth-setup");
    expect(lab(["view", "manage_credentials"])).toContain("auth-setup");
  });
  it("marks the active item by path", () => {
    const nav = buildProjectNav({ projectId: "7", location: "/projects/7/defects", role: "user", can: can(["view"]), brdV2Enabled: true });
    expect(nav.find((g) => g.key === "defects")!.items[0].active).toBe(true);
  });
});
```

- [ ] **Step 2: Run it.** `pnpm --filter @workspace/testpilot exec vitest run src/components/project-nav.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement** the table above as data, with a filter per item. For `active`:
  - Dashboard uses an exact match on `/projects/:id`.
  - Every other item matches `location.startsWith(href)`.
  - `/v2-brd` also matches `/v2-brd/:tab`.
- [ ] **Step 4: Run it.** Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Build the seven-module project navigation"`

### Task 7.2: Use it in the sidebar, and guard the admin-only pages

**Files:**
- Modify: `artifacts/testpilot/src/components/shell.tsx:86-160` and `:248-264`. Replace the `projectNav` array with `buildProjectNav(...)`, and render each group as a small heading with its items. Keep the icons through a `key → icon` map in `shell.tsx`.
- Modify: `artifacts/testpilot/src/components/shell.test.tsx`. Update the expectations, using `setRole(role, capabilities)` (`:38-80`).
- Modify: `artifacts/testpilot/src/App.tsx:129-186`. Wrap the Advanced routes in an admin-only guard. Add `RequireRole` next to `RequireCapability` in `components/require-auth.tsx`:

```tsx
export function RequireRole({ role, children }: { role: "admin"; children: React.ReactNode }) {
  const { user, ready } = useAuth();
  if (!ready) return null;
  if (user?.role !== role) return <NotFound />;
  return <>{children}</>;
}
```

- [ ] **Step 1: Update `shell.test.tsx` first.**
  - A BA sees the seven module headings and no "Exploration".
  - An admin sees "Advanced".
  - Run it. Expected: FAIL.
- [ ] **Step 2: Implement the shell change.** The global items (Integrations, System, Users) are already gated by capability at `:224-234`; leave them as they are.
- [ ] **Step 3: Guard the Advanced routes.** Wrap these routes in `<RequireRole role="admin">`: hub, explore, exploration, graph, brd, brd/:tab, plan, memory, review, fixtures, config and settings. **Do not guard** `/projects/:id/results` or `/runs/:runId`, which testers need.

  Note: hiding a page is not access control. The server policy (`capabilities.ts`) still decides what each role may do, and it already matches the ticket's matrix exactly.
- [ ] **Step 4: Run the tests.** Run `pnpm --filter @workspace/testpilot run test` and `pnpm run typecheck`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Show the seven workspace modules by role"`

### Task 7.3: Stage 7 hand-over to testing

- [ ] Write `docs/testing/brd-v3-stage-7.md` with these scenarios:
  1. Log in as each role (Admin, BA, Tester, User). The sidebar matches the module table, and Admin alone has Advanced.
  2. A BA types the URL `/projects/7/explore`: they see "not found". The API still refuses a Tester's BRD upload (403).
  3. Every module opens the right page, and the active item is highlighted.
  4. With BRD v2 off, Requirements opens the Node use-cases page.
  5. Capability checks (from the ticket's table):
     - a User cannot create anything;
     - a Tester can run and manage target login;
     - a BA can approve requirements and manage members.

---

# STAGE 8 — Discovery: gap analysis against code (TZV3-1 "defects vs code", "execution vs code")

This stage builds nothing. Nothing in either codebase reads the target application's source code, and the ticket has one line. The deliverable is a decision record that the product owner can approve.

### Task 8.1: Write the options and get a decision

**Files:** Create `docs/decisions/brd-v3-code-gap-analysis.md`

- [ ] **Step 1: Write the record.** It answers these questions, each with a recommendation:
  1. Where does the code come from: a Git URL plus a read-only token per project, or an uploaded zip? A token is a credential, so store it like `manage_credentials` secrets with `CREDENTIAL_ENCRYPTION_KEY`.
  2. What does "defects vs code" mean? Recommended: map each defect's failing route or API endpoint (already in `test_results.steps[].pageUrl` and the API evidence) to the files that serve it, using route definitions found in the code.
  3. What does "execution vs code" mean? Recommended: routes and endpoints in the code that no executed case touched, using the same map compared against `test_case_routes`, and Node's existing `routeMapAgent` output for SPA routes.
  4. Which language and framework come first (one is enough for a first slice)?
  5. Privacy: the code stays on our server and is never sent to an LLM without a per-project switch.
- [ ] **Step 2:** Review it with the product owner, then turn the approved answer into its own plan.

---

## Delivery timeline for the testing team

| Drop | Contents | Tickets | Depends on |
|---|---|---|---|
| 1 | Stage 1 | TZV3-2, TZV3-6, TZV3-7 | none |
| 2 | Stage 2 | TZV3-8, TZV3-9 (import) | 1; decision 0078 for 2.5 |
| 3 | Stage 3 | TZV3-9 | 2 |
| 4 | Stage 4 | TZV3-10 | 3 (uses `startPlanRun` and the run-finished hook) |
| 5 | Stage 5 | TZV3-11, Dashboard | 4 |
| 6 | Stage 6 | Gap Analysis (execution vs BRD) | 2 |
| 7 | Stage 7 | TZV3-1, TZV3-4, TZV3-5 | 3–6 merged |
| 8 | Stage 8 | Gap Analysis (code): decision only | none |

Each drop ships with its `docs/testing/brd-v3-stage-N.md` pack. The testing team signs off a drop when every scenario in its pack passes, or has an agreed bug ticket.

## Open questions for the product owner (none block Stage 1)

1. D2: are cases approved in Python runnable at once, or must a Tester approve them again in Node?
2. D5: should automatic defects also include blocked cases (`includeBlocked`)? It defaults to off.
3. TZV3-10: should defects stay in TestoriumZ only, or also go to Jira automatically (`pushToJira`)?
4. TZV3-1 roles: the matrix is implemented already. Confirm it so the ticket comment can be closed.
5. Scheduling follows the creator's UTC offset and does not follow daylight-saving changes. Is that acceptable for this release? (India has no DST.)
