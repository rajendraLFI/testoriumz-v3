# syntax=docker/dockerfile:1
# One Dockerfile, four images (decision 0001, "Worker split"):
#   api    - FastAPI; also used for Celery Beat. No Chromium, no Docling.
#   parse  - "documents" queue: Docling + Tesseract OCR.
#   llm    - "ai" queue: Gemini through llm/provider.py.
#   exec   - "execution" queue: Playwright + Chromium.
# Build from the backend/ folder, for example:
#   docker build --target api -t tzv3-api backend

ARG PYTHON_IMAGE=python:3.14-slim

FROM ghcr.io/astral-sh/uv:latest AS uv

# ---- shared base: core dependencies only --------------------------------------------
FROM ${PYTHON_IMAGE} AS base
COPY --from=uv /uv /uvx /bin/
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
RUN groupadd --system app && useradd --system --gid app --home-dir /app app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY src ./src
COPY migrations ./migrations
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ---- api ----------------------------------------------------------------------------
FROM base AS api
USER app
EXPOSE 8000
CMD ["uvicorn", "testoriumz.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

# ---- llm worker ---------------------------------------------------------------------
FROM base AS llm
USER app
CMD ["celery", "-A", "testoriumz.jobs.celery_app", "worker", "-Q", "ai", "--loglevel=INFO"]

# ---- parse worker -------------------------------------------------------------------
FROM base AS parse
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra parse
USER app
CMD ["celery", "-A", "testoriumz.jobs.celery_app", "worker", "-Q", "documents", "--loglevel=INFO"]

# ---- exec worker --------------------------------------------------------------------
FROM base AS exec
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra exec \
    && playwright install --with-deps chromium \
    && chown -R app:app /ms-playwright
USER app
CMD ["celery", "-A", "testoriumz.jobs.celery_app", "worker", "-Q", "execution", "--concurrency=2", "--loglevel=INFO"]
