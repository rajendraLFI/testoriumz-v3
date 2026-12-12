# 0004: Auth, sessions and roles

- **Status:** Accepted on 2026-12-12 by the user, with the six points to confirm.
- **Date:** 2026-12-12
- **Stage:** V1 (Platform)
- **Plan:** `docs/plans/2026-12-11-v3-react-python-plan.md`, Stage V1, Task 1.1
- **Builds on:** decision 0001, V-B (authentication), V-C (roles), V-D (project scope)
- **Stage sheet:** `docs/stages/v1-platform.md`

## Context

V0 has no logins. Every request gets a fixed admin context when `TZ_DEV_AUTH=true`, and
is refused otherwise. V1 replaces this with real users, sessions, roles and projects.

TestoriumZ will hold passwords for the systems under test and will drive a real browser
against them. So signing up must not give access by itself, and every route must be
closed unless it is opened on purpose.

This record fixes the details that decision 0001 left to V1. No new dependency is needed:
everything uses the standard library and the packages approved in 0001 (FastAPI, SQLAlchemy,
Redis).

## Decisions

### A1: Accounts

- **Register** (`POST /api/auth/register`, open): name, email, password. It always creates
  a `pending` user with role `user`, and always answers **202** with the same body, even
  when the email is already taken. A different answer would tell anyone which emails
  have accounts.
- **Email** is trimmed and lower-cased by the app before it is stored or looked up. It is
  unique within a tenant.
- **An admin approves** a pending user and gives them a role
  (`POST /api/admin/users/{id}/approve`). An admin can later change a user's role or
  status (`PATCH /api/admin/users/{id}`). Status is `pending`, `active` or `disabled`.
- **The last active admin** cannot be demoted or disabled: the request answers 409
  `last_admin`. Otherwise the system could lose every admin, and only the command line
  could fix it.
- **The first admin** is made by a command-line script, never over HTTP (see A7).

### A2: Passwords

- Hashed with the standard library's `hashlib.scrypt`: a random 16-byte salt and
  N = 2^14, r = 8, p = 1 (about 16 MB of memory per hash).
- Stored as `scrypt$N$r$p$<salt hex>$<hash hex>`. The cost settings are stored with each
  hash, so they can be raised later without breaking old passwords.
- **Rule:** at least **12 characters**. Nothing else (no forced symbols or digits), and
  at most 256 characters, so a huge input cannot be used to slow the server.
- A broken or unknown stored value never matches, and never raises an error.
- Hashing is slow on purpose, so it runs in a worker thread (`asyncio.to_thread`) and
  never blocks other requests.
- **Change password** (`POST /api/auth/password`) needs the current password. It ends the
  user's **other** sessions; the current one stays signed in.
- **Forgotten passwords:** there is no email in V1, so there is no self-service reset. An
  admin can set a temporary password for a user (`POST /api/admin/users/{id}/password`).
  This also ends all of that user's sessions.

### A3: Sign in and sign out

- **Login** (`POST /api/auth/login`) answers the **same 401 `wrong_credentials`** for an
  unknown email, a wrong password and a disabled account. For an unknown email it still
  computes one hash, so the answer takes the same time and does not reveal which emails
  exist.
- **One exception:** a `pending` user who gives the **correct** password gets **403
  `awaiting_approval`**. They already know the account exists, and "wrong password" would
  only confuse them.
- **Too many failed logins:** after **10 failed attempts** for the same email from the
  same IP address within **15 minutes**, login answers **429 `too_many_attempts`** until
  the window ends. The counter lives in Redis (already in the stack). A successful login
  clears it. The limits are settings (`TZ_LOGIN_MAX_FAILURES`, `TZ_LOGIN_WINDOW_SECONDS`).
- **Logout** (`POST /api/auth/logout`) deletes the session row and clears the cookie.

### A4: Sessions

- A session is a row in `user_sessions`. The cookie holds a random 32-byte token
  (`secrets.token_urlsafe(32)`); the database holds only its **SHA-256**. A copy of the
  database therefore contains no usable sessions.
- **Lifetime:** 14 days, **sliding**: each use moves the expiry to 14 days from now, but
  the row is written **at most once an hour**, so ordinary browsing causes no extra writes.
  Setting: `TZ_SESSION_DAYS=14`.
- **Every request reads the user again.** A role change or a disable takes effect on the
  user's very next request. The session row only says who the user is; it never holds
  the role.
- An admin disable also deletes all of that user's sessions at once.
- **Clean-up:** a daily Celery Beat task deletes expired sessions (and, from Task 1.6,
  idempotency keys older than 24 hours).

### A5: Cookie

- Name `tp_session`; `HttpOnly`; `SameSite=Lax`; `Path=/`; it expires with the session.
- **`Secure`** is on unless `TZ_ENV` is `local` or `test`.
- **Production must be served over HTTPS.** The current product learned this the hard way:
  a `Secure` cookie on a plain-HTTP site is silently dropped by the browser. Sign-in then
  "works" and the very next request is 401. The API logs a warning at startup if `Secure`
  is on while `TZ_PUBLIC_URL` (new setting, the address people use) does not start with
  `https://`.

### A6: CSRF (requests forged by another website)

- Every request that is **not** `GET`, `HEAD` or `OPTIONS` must carry the header
  **`X-Requested-With: tp`**, otherwise 403 `csrf`.
- Why this is enough: a browser will not send a custom header to another site's address
  unless that site allows it with CORS, and the API does not enable CORS. Together with
  `SameSite=Lax`, a forged form or link from another site cannot act for a signed-in user.
- The web app's API client adds the header to every call. Sign-in and registration need
  it too.

### A7: The seed-admin command

- `uv run python -m testoriumz.platform.seed_admin` reads `ADMIN_EMAIL` and
  `ADMIN_PASSWORD` from the environment (never from command-line arguments, which show
  up in the process list and shell history).
- It creates an **active admin**, or makes an existing user an active admin. It applies
  the same 12-character rule. It prints the result without the password.
- There is **no HTTP route** for it: it is the only way to create an admin when there is
  no admin yet.

### A8: Roles and capabilities (V-C)

- Four roles: `admin`, `BA`, `tester`, `user`. Routes check **capabilities**, never role
  names. A role is not a rank: a BA edits requirements but must not run tests against
  live systems; a tester runs tests but must not manage integrations.
- The matrix is the current product's (read on 2026-12-11 from
  `artifacts/api-server/src/lib/auth/capabilities.ts`):

| Capability | admin | BA | tester | user |
|---|:-:|:-:|:-:|:-:|
| `view` | ✓ | ✓ | ✓ | ✓ |
| `manage_requirements` | ✓ | ✓ | | |
| `generate_plan` | ✓ | ✓ | ✓ | |
| `explore` | ✓ | | ✓ | |
| `execute` | ✓ | | ✓ | |
| `edit_cases` | ✓ | ✓ | ✓ | |
| `manage_projects` | ✓ | | | |
| `manage_members` | ✓ | ✓ | | |
| `manage_credentials` | ✓ | | ✓ | |
| `manage_integrations` | ✓ | | | |
| `manage_users` | ✓ | | | |

- A table-driven test checks every role × capability against this table (R1.3).
- An unknown role has no capabilities.
- The display label of each role ("Business analyst", "Test lead" …) is text in
  configuration, not code.

### A9: Project scope (V-D)

- The web app sends **`X-Project-Id`** on project pages. A `project_id` in the path must
  match it (`RequestContext.check_project`, V0).
- **Admins** reach every project. **Everyone else** needs a `project_members` row;
  otherwise 403 `not_a_member`. (The current product answers 404 here, to hide that a
  project exists. V3 keeps the plan's 403: project ids are random UUIDv7 values, and the
  project list only ever shows a user their own projects.)
- `GET /api/projects` lists member projects, or all projects for an admin.
- **Capability and membership are separate checks.** A tester may run tests, but only in
  projects they belong to.

### A10: Closed by default

- **Every route needs a session**, except: `POST /api/auth/register`,
  `POST /api/auth/login`, `GET /api/health`. A call without a valid session → 401
  `not_signed_in`.
- This is enforced **once, for the whole app**, not route by route. A route added later is
  closed even if its author forgets. A test walks every route in the app and fails if a
  route outside the list above answers anything but 401 without a session.
- **`TZ_DEV_AUTH` is removed** (R1.5: "there is no second auth mode"). Local development
  and tests sign in like everyone else; tests use helpers that create a user and a session.
- **One tenant per installation** in V3: a new setting `TZ_TENANT_ID` (default
  `default`) is used for every user and project. The `tenant_id` columns stay, so more
  tenants can be added later without changing the tables.

### A11: The V0 demo job

- `POST /api/jobs/demo` stays for checking the job system, but needs a session **and** the
  `manage_users` capability (admins only).
- `GET /api/jobs/{id}` and its event stream need a session, and only show a job from the
  user's own project (`get_scoped`, V0).

## What is not in V1

- Email (verification, password-reset links, notices). Needs a mail decision first.
- Single sign-on (SAML, OIDC), two-factor sign-in.
- More than one tenant per installation.
- Moving users from the current product (decided in V12, open question 5).

## Consequences

- One sign-in path for people, tests and local development. No hidden back door.
- Every route is closed unless listed in A10, and a test keeps it that way.
- New settings: `TZ_SESSION_DAYS`, `TZ_LOGIN_MAX_FAILURES`, `TZ_LOGIN_WINDOW_SECONDS`,
  `TZ_PUBLIC_URL`, `TZ_TENANT_ID`. Removed setting: `TZ_DEV_AUTH`.
- Production needs HTTPS (A5).
- No new dependency.

## Points to confirm with the approval

These go beyond what the plan's Task 1.1 lists. Each comes from a lesson in the current
product, or from a gap the plan leaves open.

1. **Failed-login limit** (A3): 10 failures per email and IP in 15 minutes, counted in
   Redis. The plan has no limit; without one, passwords can be guessed without end.
2. **Last-admin guard** (A1): the last active admin cannot be demoted or disabled.
3. **Admin sets a temporary password** (A2): the only way back in after a forgotten
   password until email exists.
4. **One tenant per installation** (A10), with `TZ_TENANT_ID`. The plan does not say
   which tenant a new user belongs to.
5. **Remove `TZ_DEV_AUTH`** (A10), and the demo job becomes admin-only (A11).
6. **403, not 404,** for a project the user is not a member of (A9), as the plan says.

## Approval

- [x] Approved by the user on 2026-12-12, including the six points to confirm.
