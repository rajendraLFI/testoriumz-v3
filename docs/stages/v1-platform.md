# Stage V1: Platform (users, sessions, roles, projects, shell)

- **Status:** Approved on 2026-12-12 by the user, together with decision 0004 and the `tzv3-web` container.
- **Date:** 2026-12-12
- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md`, Stage V1 (Tasks 1.1–1.6, S.1)
  and §7.1 (shell and navigation)
- **Decision record:** `docs/decisions/0004-v3-auth-sessions-roles.md`
- **Effort in the plan:** 2.5–3.5 weeks

## Goal

People sign in, see only the projects they belong to, and see only what their role allows.
Every API route is closed unless it is opened on purpose. The API follows one set of
conventions (errors, retries, revisions, paging) that every later stage reuses.

At the end of V1 a tester can:

- register and see "awaiting approval";
- be approved by an admin as a tester, sign in, and see only their projects;
- see that a BA's navigation has no run buttons;
- sign out;
- as an admin, create a project with its first environment and add members;
- double-click "Create environment" and still get one environment;
- see "changed since you loaded it" when approving something that changed.

## Requirements

| ID | Requirement | How we know it is done |
|---|---|---|
| R1.1 | Register (pending), log in, log out, change password; the first admin comes from a command-line script | A pending user cannot log in (403 `awaiting_approval`); the script creates an active admin |
| R1.2 | An admin approves users and sets roles | An approved user logs in with the given role |
| R1.3 | Capabilities as in the current product's matrix (0004, A8) | A table-driven test covers every role × capability |
| R1.4 | Projects and members; admins see all projects, others only their own | A tester sees only their projects; a wrong `X-Project-Id` → 403 |
| R1.5 | Every route except sign-in, registration and health needs a session | A call without a session → 401; a test walks every route |
| R1.6 | Routes check capabilities | A BA calling a run route → 403 `missing_capability` |
| R1.7 | React shell: sign-in, register, project list, the 7 modules, an admin-only Admin section | The navigation shows only the modules the role allows |
| R1.8 | Writes accept an `Idempotency-Key` header | Posting the same item twice with one key creates one item |
| R1.9 | Updates and approvals of versioned items need `If-Match` | An approval with an old revision → 409 `version_changed` |
| R1.10 | All errors are problem details; every response has `X-Correlation-Id` | A 403 body has `code: missing_capability`; its log line has the same id |
| R1.11 | Lists use cursor paging (`?cursor=&limit=`, max 200) | 120 items come back as 50 + 50 + 20 |
| R1.12 | Environments have a `restricted` flag that only admins set | A tester cannot set it |

## Tasks

Each task: write the tests first, see them fail, implement, then run pytest, ruff,
ruff format and mypy (and the web typecheck and tests for Task 1.5).

### Task 1.2: Pure helpers

- `platform/capabilities.py`, `platform/passwords.py`, `platform/tokens.py`;
  test `tests/test_platform_pure.py` (as in the plan).
- **Added to the plan's tests** (lessons from the reference, 0004 A2):
  - a stored value with an empty salt or hash never matches
    (`scrypt$16384$8$1$$` must not accept any password);
  - a password over 256 characters is refused (`too_long`).

### Task 1.3: Tables and migration `0002_platform`

- `platform/models.py`: `users`, `user_sessions`, `projects`, `project_members`,
  `project_environments` (columns as in the plan).
- `project_environments.restricted` (bool, default false) is added **here** rather than in
  Task 1.6, so the environments table is made once.
- Live test: upgrade → downgrade → upgrade with no schema difference.

### Task S.1: Next module for a project

- `platform/project_stage.py` (pure, as in the plan). Until V9 the counts that do not
  exist yet are zero, so every project shows "Requirements" as its next module.
- `status_line(progress)` in the same module gives the one line on the project card
  (plan §7.1, added 2026-12-12 after the plan review). It checks in the same order as
  `next_module`, so the line explains the column: "No document yet", "7 of 10 criteria
  reviewed", "9 of 12 cases approved", "Ready to run", and so on. `GET /projects` returns
  it as `status_line`. Last activity and the list view wait for the counts of V9.

### Task 1.4: Sessions, capability checks, routes

- `platform/context.py`: `context_from_session`, `require(capability)`,
  `require_csrf_header`.
- `platform/auth_api.py`, `platform/admin_api.py`, `platform/projects_api.py`,
  `platform/seed_admin.py`, `platform/login_limit.py` (Redis counter, 0004 A3).
- `api/deps.py`: `get_context` uses the session. `TZ_DEV_AUTH` is removed from `config.py`,
  `.env.example`, `.env` and the V0 tests.
- `config.py`: `session_days`, `login_max_failures`, `login_window_seconds`, `public_url`,
  `tenant_id`.
- Daily Beat task: delete expired sessions.
- Routes:

| Route | Who |
|---|---|
| `POST /auth/register`, `POST /auth/login` | anyone |
| `POST /auth/logout`, `POST /auth/password`, `GET /me` | signed in |
| `GET /admin/users?status=`, `POST /admin/users/{id}/approve`, `PATCH /admin/users/{id}`, `POST /admin/users/{id}/password` | `manage_users` |
| `GET /projects` | signed in (member projects; all for admins) |
| `POST /projects` (with the first environment, for the 2-step "New project" dialog) | `manage_projects` |
| `POST /projects/{project_id}/members` (the person by `user_id` or `email`, exactly one; added on 2026-12-12 with the user's approval, because a BA cannot list users), `DELETE /projects/{project_id}/members/{user_id}` | `manage_members` |
| `GET /projects/{project_id}/environments` | `view` |
| `POST /projects/{project_id}/environments` | `manage_projects`; `restricted` only by admins |
| `POST /projects/{project_id}/runs` | `execute`: a stub that answers 501 until V4, so R1.6 can be tested |

- **Tests** (`tests/test_platform_api.py`): the plan's list, plus:
  - a walk over every route in the app: without a session, everything except the three
    open routes answers 401;
  - unknown email, wrong password and disabled account all give the same 401;
  - the 11th failed login in the window → 429; a success clears the counter;
  - the last admin cannot be demoted or disabled → 409 `last_admin`;
  - a disabled user's existing session stops working on the next request;
  - change password ends the user's other sessions but not the current one;
  - the cookie is `HttpOnly` and `SameSite=Lax`, and `Secure` outside local/test.

### Task 1.6: API conventions

- `platform/conventions.py` (`check_revision`, cursors), `platform/idempotency.py`;
  table `idempotency_keys` in migration `0003_conventions`; errors become problem
  details; audit rows keep the correlation id (V0 already stores it, so this is a check).
- The daily clean-up task also deletes idempotency keys older than 24 hours.
- Tests as in the plan (`tests/test_platform_conventions.py` and the API tests).
- The web client is regenerated (`api:gen`), because the error shape changes.

### Task 1.5: React shell

Done last, so it is built on the final API and error shape.

- `api/client.ts`: `credentials: "include"`; `X-Requested-With: tp` on every non-GET;
  `X-Project-Id` on project pages; a 401 goes to `/sign-in`.
- `auth/AuthProvider.tsx`; pages `SignIn`, `Register`, `Projects`, `admin/Users`;
  `components/Shell.tsx`, `components/RequireCapability.tsx`.
- `nav/projectNav.ts`: `buildProjectNav(capabilities)` with the groups from §7.1:
  **Plan** (Dashboard, Requirements, Test Plan), **Execute** (Test Lab, Defects),
  **Analyse** (Reports, Gap Analysis); Admin needs `manage_users`. Count badges stay hidden
  until V9.
- **Role labels** (decision 0004, A8; added 2026-12-12 after the plan review): the
  setting `TZ_ROLE_LABELS` (JSON, names only the roles it changes) holds the display text;
  `GET /api/me` returns `role_labels` for every role, and the web app shows those. A role
  the setting does not name keeps its default label; an unknown role in it stops start-up.
- Screens follow `design/mockups/projects.html` and `new-project.html` for content and
  flow. The mockup CSS files are not imported; the look comes from the V0 Tailwind tokens.
- Each page has a Testing Library test: the sign-in error, the pending message, the project
  list, nav items hidden by capability.
- **Container `tzv3-web`** (`nginx:alpine`): serves the built app and passes `/api` to
  `tzv3-api`, on host port `TZ_HOST_PORT_WEB` (default 18080). Development keeps using
  `pnpm --filter @tz/web dev`. README documents both.

## What was read in the reference, and what V3 does differently

Read on 2026-12-12 (read only, nothing copied) in the current product,
`artifacts/api-server/src/lib/auth/` and `src/routes/auth.ts`:

| Reference | V3 |
|---|---|
| Capability matrix; capabilities, not a role rank | **Kept** as the starting design (0004 A8) |
| Session token in the cookie, SHA-256 in the database; role and status read again on every request | **Kept** (0004 A4) |
| Same answer for unknown email and wrong password, with a dummy hash for equal timing; pending + correct password is told "awaiting approval" | **Kept** (0004 A3) |
| Registration answers 202 even for a taken email | **Kept** (0004 A1) |
| A stored hash with an empty salt or digest once matched any password | **Test added** (Task 1.2) |
| `Secure` cookie on a plain-HTTP site made sign-in silently fail | **Startup warning** and HTTPS rule (0004 A5) |
| Sign-in checked once for the whole router, with a small list of open routes | **Kept**, plus a test that walks every route (0004 A10) |
| Session lifetime 7 days, fixed | **14 days, sliding** (plan) |
| Failed-login limit through the `express-rate-limit` package, per IP | **Redis counter per email and IP**, no new package (0004 A3) |
| Password reset by email link | **Not in V1** (no email); an admin sets a temporary password (0004 A2) |
| A non-member gets 404 for a project | **403 `not_a_member`**, as the plan says (0004 A9) |
| scrypt N = 2^15 | **N = 2^14** (plan); cost is stored per hash, so it can be raised later |
| Logout marks the session revoked | **Deletes** the row (plan) |

## Containers

V1 adds one container: **`tzv3-web`** (Task 1.5). The other eight are unchanged.

## Risks

- **Removing `TZ_DEV_AUTH`** changes the V0 tests and the local stack: after V1, local use
  starts with the seed-admin command. README and `.env.example` will say so.
- **The error shape changes** in Task 1.6, so the V0 tests for errors and the generated web
  client change with it.
- **Password hashing cost** makes the test suite slower. Tests use a fast cost setting
  through a fixture; the real cost is checked once.

## Done when

- Every requirement above has a passing test.
- pytest, ruff, ruff format, mypy, the web typecheck and the web tests pass, locally and in
  CI.
- The live migration tests pass against the Docker stack.
- The testers' check at the top of this sheet works by hand in the running stack.

## Approval

- [x] Approved by the user on 2026-12-12.
