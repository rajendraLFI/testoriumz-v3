# TestoriumZ V3

TestoriumZ V3 turns business requirement documents into tests and runs them:

> document → requirements → use cases → acceptance criteria → test ideas → test cases →
> test data → Test Lab → execution → defects → reports and gap analysis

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

The API answers on http://127.0.0.1:8000/api/health. Every port binds to `127.0.0.1`.

## Develop

```
cd backend && uv sync && uv run pytest -q
pnpm install && pnpm --filter @tz/web run test
```

See `CLAUDE.md` for the working rules and every command.
