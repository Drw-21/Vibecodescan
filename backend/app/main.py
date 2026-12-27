from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import APIRouter, FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import models  # noqa: F401
from app.bootstrap import ROUTERS, register_hooks
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.middleware.http import (
    AdmissionMiddleware,
    BodyLimitMiddleware,
    RateLimitMiddleware,
    RequestMiddleware,
)

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    log.info("started", environment=get_settings().environment)
    yield
    get_engine().dispose()
    log.info("stopped")


def create_app() -> FastAPI:
    configure_logging()
    register_hooks()
    settings = get_settings()
    show_docs = settings.environment != "production"
    application = FastAPI(
        title="BusinessOS API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs" if show_docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if show_docs else None,
    )
    install_error_handlers(application)
    # The last one added runs first.
    application.add_middleware(
        AdmissionMiddleware,
        places=settings.database_pool_size,
        max_wait_seconds=settings.busy_wait_seconds,
    )
    application.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_bytes)
    application.add_middleware(RateLimitMiddleware)
    application.add_middleware(RequestMiddleware)

    api = APIRouter(prefix="/api/v1")
    for router in ROUTERS:
        api.include_router(router)
    application.include_router(api)

    @application.get("/health/live", tags=["Health"])
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/health/ready", tags=["Health"])
    def ready(response: Response) -> dict[str, str]:
        """Ready means PostgreSQL answers. Redis being down only slows background work."""
        result = {"database": "ok", "redis": "ok"}
        try:
            with get_engine().connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            result["database"] = "unavailable"
            response.status_code = 503
        try:
            with Redis.from_url(settings.redis_url, socket_timeout=0.5) as redis:
                redis.ping()
        except (RedisError, OSError):
            result["redis"] = "unavailable"
        return result

    # Reached only from inside the private network; the public proxy forwards /api alone.
    @application.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return application


app = create_app()
