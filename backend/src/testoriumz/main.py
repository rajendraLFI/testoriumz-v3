"""The app factory. `uvicorn testoriumz.main:create_app --factory` runs it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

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

ROUTERS = (health_router, jobs_router)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    engine = make_engine(settings)  # connects on first use, not here
    sessionmaker = make_sessionmaker(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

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

    install_error_handlers(app)
    app.add_middleware(CorrelationIdMiddleware)

    api = APIRouter()
    for router in ROUTERS:
        api.include_router(router)
    app.include_router(api, prefix="/api")
    return app
