"""The app factory. `uvicorn testoriumz.main:create_app --factory` runs it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import APIRouter, Depends, FastAPI

from testoriumz.api.errors import install_error_handlers
from testoriumz.api.health import default_health_checks
from testoriumz.api.health import router as health_router
from testoriumz.api.middleware import CorrelationIdMiddleware
from testoriumz.config import Settings
from testoriumz.db.session import make_engine, make_sessionmaker
from testoriumz.jobs.api import router as jobs_router
from testoriumz.jobs.celery_app import celery_enqueue
from testoriumz.jobs.models import SqlJobStore
from testoriumz.logging_config import configure_logging
from testoriumz.modules.documents.api import router as documents_router
from testoriumz.modules.documents.sql import SqlDocumentStore
from testoriumz.platform.admin_api import router as admin_router
from testoriumz.platform.auth_api import public_router as auth_public_router
from testoriumz.platform.auth_api import router as auth_router
from testoriumz.platform.context import get_context, require_csrf_header
from testoriumz.platform.idempotency import IdempotencyMiddleware
from testoriumz.platform.login_limit import RedisLoginLimiter
from testoriumz.platform.projects_api import router as projects_router
from testoriumz.platform.sql import SqlPlatformStore
from testoriumz.storage.s3 import ObjectStore

log = structlog.get_logger(__name__)

# Open without a session (decision 0004, A10). Keep this list short.
PUBLIC_ROUTERS = (health_router, auth_public_router)
# Everything else: `get_context` runs for every route here, so each needs a session.
PRIVATE_ROUTERS = (auth_router, admin_router, projects_router, jobs_router, documents_router)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    engine = make_engine(settings)  # connects on first use, not here
    sessionmaker = make_sessionmaker(engine)

    login_limiter = RedisLoginLimiter(
        settings.redis_url,
        max_failures=settings.login_max_failures,
        window_seconds=settings.login_window_seconds,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await login_limiter.close()
        await engine.dispose()

    if settings.secure_cookies and not settings.public_url.startswith("https://"):
        # A Secure cookie on a plain-HTTP site is dropped by the browser: sign-in "works"
        # and the next request is 401 (decision 0004, A5).
        log.warning("secure_cookie_without_https", public_url=settings.public_url)

    local = settings.env in ("local", "test")
    app = FastAPI(
        title="TestoriumZ V3",
        version="0.1.0",
        lifespan=lifespan,
        openapi_url="/api/openapi.json",
        docs_url="/api/docs" if local else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = sessionmaker
    app.state.job_store = SqlJobStore(sessionmaker)
    app.state.enqueue = celery_enqueue
    app.state.health_checks = default_health_checks(settings, sessionmaker)
    app.state.platform_store = SqlPlatformStore(sessionmaker)
    app.state.login_limiter = login_limiter
    app.state.document_store = SqlDocumentStore(sessionmaker)
    # Connects on first use, not here.
    app.state.object_store = ObjectStore.from_settings(settings)

    install_error_handlers(app)
    # Added first, so it runs inside the correlation-id middleware: replays get an id too.
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(CorrelationIdMiddleware)

    # Every write, open or not, needs the CSRF header (decision 0004, A6).
    api = APIRouter(dependencies=[Depends(require_csrf_header)])
    for router in PUBLIC_ROUTERS:
        api.include_router(router)
    private = APIRouter(dependencies=[Depends(get_context)])
    for router in PRIVATE_ROUTERS:
        private.include_router(router)
    api.include_router(private)
    app.include_router(api, prefix="/api")
    return app
