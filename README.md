# TestoriumZ V3

TestoriumZ V3 turns business requirement documents into tests and runs them:

> document → requirements → use cases → acceptance criteria → test ideas → test cases →
> test data → Test Lab → execution → defects → reports and gap analysis

## Architecture

`docs/architecture/architecture.html` (interactive) and `architecture.png` show the
containers and how they talk. Its source is `architecture.json`.

## Layout

| Folder | What it holds |
|---|---|
| `backend/` | The Python backend (package `testoriumz`): FastAPI, Postgres + pgvector, Celery workers |
| `web/` | The React app (`@tz/web`) |
| `design/mockups/` | UI mockups: content and flow, not the final look |
| `docs/plans/` | The implementation plan and the plans it builds on |
| `docs/spec/` | The discovery spec, the SRS and the Jira backlog |
| `docs/decisions/` | Decision records (start with `0001-v3-architecture.md`) |
| `docs/stages/` | One stage sheet per stage |
| `docker/` | The local Docker Compose stack |

## What you need

- Python 3.14 and [uv](https://docs.astral.sh/uv/)
- Node.js 22.22.2 or newer and pnpm 11
- Docker with Compose

## Start

```
cp .env.example .env          # then replace every "change-me"
docker compose --env-file .env -f docker/docker-compose.yml up --build
```

Open the app at http://127.0.0.1:18080 (`TZ_HOST_PORT_WEB`). The `tzv3-web` container
serves it and passes `/api` to the API, so the page and the API share one address. The API
also answers directly on http://127.0.0.1:8000/api/health (`TZ_HOST_PORT_API`). Every port
binds to `127.0.0.1`.

### The first admin

Every route except sign-in, registration and health needs a session, and new accounts
wait for an admin's approval. Create the first admin once, from the running API container
(the password goes in the environment, never on the command line):

```
docker exec -e ADMIN_EMAIL=you@example.com -e ADMIN_PASSWORD='at least 12 characters' \
  tzv3-api python -m testoriumz.platform.seed_admin
```

Running it again for an existing email makes that user an active admin with the new
password. Outside local and test, the session cookie is `Secure`, so the site must be
served over HTTPS and `TZ_PUBLIC_URL` must start with `https://`.

### Containers

Every container is named `tzv3-<role>` and labelled `app=testoriumz-v3`:
`docker ps --filter label=app=testoriumz-v3` lists exactly this application.

| Container | Role |
|---|---|
| `tzv3-db` | Database (Postgres + pgvector) |
| `tzv3-queue` | Job queue (Redis) |
| `tzv3-storage` | File storage (MinIO) |
| `tzv3-web` | The web app (nginx): serves the built React app and passes `/api` to `tzv3-api` |
| `tzv3-api` | Backend API |
| `tzv3-scheduler` | Timed jobs (Celery Beat), same image as the API |
| `tzv3-worker-ai` | AI jobs (`ai` queue) |
| `tzv3-worker-documents` | Document reading: Docling and Tesseract OCR (`documents` queue) |
| `tzv3-worker-exec` | Test execution in Chromium (`execution` queue) |

## Develop

```
cd backend && uv sync && uv run pytest -q
pnpm install && pnpm --filter @tz/web run test
```

### The web app with live reload

`tzv3-web` serves a built copy. While changing the web app, run the development server
instead; it reloads on every save and passes `/api` to the API given in
`API_PROXY_TARGET`:

```
API_PROXY_TARGET=http://127.0.0.1:18000 pnpm --filter @tz/web run dev    # http://localhost:5173
```

Use the API's host port from `.env` (`TZ_HOST_PORT_API`; 8000 by default). After an API
change, regenerate the client with `pnpm --filter @tz/web run api:gen`. To rebuild the
container after a web change: `docker compose --env-file .env -f docker/docker-compose.yml
up -d --build web`.

See `CLAUDE.md` for the working rules and every command.
