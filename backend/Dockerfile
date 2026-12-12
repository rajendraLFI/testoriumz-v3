# syntax=docker/dockerfile:1
# One Dockerfile, four images (decision 0001, "Worker split"):
#   api    - FastAPI; also used for Celery Beat. No Chromium, no Docling.
#   parse  - "documents" queue: Docling + Tesseract OCR.
#   llm    - "ai" queue: Gemini through llm/provider.py.
#   exec   - "execution" queue: Playwright + Chromium.
# Build from the backend/ folder, for example:
#   docker build --target api -t tzv3/api backend
#
# Layer order: system packages and Python dependencies first, the app code last. A code
# change then rebuilds only the last small layers, never Chromium or Docling.

ARG PYTHON_IMAGE=python:3.14-slim

FROM ghcr.io/astral-sh/uv:latest AS uv

# ---- shared base: Python, uv, the app user, core dependencies (no app code) ----------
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

# ---- api (also the scheduler) -------------------------------------------------------
FROM base AS api
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev
USER app
EXPOSE 8000
CMD ["uvicorn", "testoriumz.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

# ---- llm worker ---------------------------------------------------------------------
FROM base AS llm
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev
USER app
CMD ["celery", "-A", "testoriumz.jobs.celery_app", "worker", "-Q", "ai", "--loglevel=INFO"]

# ---- parse worker -------------------------------------------------------------------
FROM base AS parse
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
# PyTorch and the NVIDIA libraries are single files of up to 0.5 GB: a longer timeout and
# fewer parallel downloads keep a slow connection from failing them.
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_HTTP_TIMEOUT=300 UV_CONCURRENT_DOWNLOADS=4 \
    uv sync --frozen --no-dev --extra parse --no-install-project
# Docling's layout and table models are built into the image (decision 0016, P4): nothing
# is downloaded at run time, and no document leaves the installation. Tesseract needs no
# download. This layer changes only when Docling does.
RUN /app/.venv/bin/docling-tools models download layout tableformer -o /opt/docling-models \
    && chmod -R a+rX /opt/docling-models
ENV TZ_PARSE_MODELS_PATH=/opt/docling-models \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra parse
USER app
CMD ["celery", "-A", "testoriumz.jobs.celery_app", "worker", "-Q", "documents", "--loglevel=INFO"]

# ---- exec worker --------------------------------------------------------------------
FROM base AS exec
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# Playwright's bundled Node.js needs libatomic1, which the slim image lacks.
# `playwright install --with-deps` then adds Chromium's own system libraries.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra exec --no-install-project \
    && playwright install --with-deps chromium \
    && chown -R app:app /ms-playwright
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra exec
USER app
CMD ["celery", "-A", "testoriumz.jobs.celery_app", "worker", "-Q", "execution", "--concurrency=2", "--loglevel=INFO"]
