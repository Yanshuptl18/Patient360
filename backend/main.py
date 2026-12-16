"""Patient360: FastAPI Application Entrypoint."""

import hmac
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware

import backend.models  # noqa: F401 (register models with Base)
from backend.api.v1 import api_router
from backend.core.config import settings
from backend.core.database import Base, engine
from backend.core.exceptions import register_exception_handlers
from backend.core.logging import setup_logging
from backend.core.metrics import MetricsMiddleware, generate_prometheus_response

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager for startup and shutdown hooks."""
    setup_logging(debug=settings.DEBUG)
    logger.info(f"Starting {settings.PROJECT_NAME} v{settings.VERSION} [{settings.ENVIRONMENT}]")

    if settings.is_production:
        logger.info("Skipping automatic schema creation in production; schema changes must use reviewed Alembic migrations.")
    else:
        try:
            Base.metadata.create_all(bind=engine)
            logger.info("Database tables initialized successfully.")
        except Exception as exc:
            logger.warning("Could not automatically initialize database tables: %s", type(exc).__name__)

    yield
    logger.info(f"Shutting down {settings.PROJECT_NAME}")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Evidence-grounded healthcare intelligence and bounded RAG platform.",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url=f"{settings.API_V1_STR}/docs",
    redoc_url=f"{settings.API_V1_STR}/redoc",
    lifespan=lifespan,
)

# Configure Prometheus Metrics Middleware
app.add_middleware(MetricsMiddleware)

# Configure CORS Middleware with explicit methods and headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-Metrics-Token"],
)

# Register Custom Exception Handlers
register_exception_handlers(app)

# Mount API Routers
app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/", tags=["Root"])
def root() -> dict[str, str]:
    """Root metadata endpoint."""
    return {
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "docs_url": f"{settings.API_V1_STR}/docs",
        "health_url": f"{settings.API_V1_STR}/health",
        "notice": "Patient360 is an informational and research synthesis platform. Not a medical device.",
    }


@app.get("/health", tags=["System Health"])
def basic_health() -> dict[str, str]:
    """Basic liveness ping for container orchestrators."""
    return {"status": "OK", "version": settings.VERSION}


@app.get("/health/live", tags=["System Health"])
def root_live() -> dict[str, str]:
    """Root liveness probe."""
    return {"status": "alive", "version": settings.VERSION}


@app.get("/health/ready", tags=["System Health"])
def root_ready(response: Response) -> object:
    """Root readiness probe delegating to API v1 health probe."""
    from backend.api.v1.health import get_health

    return get_health(response)


@app.get("/health/release", tags=["System Health"])
def root_release() -> dict[str, str | bool]:
    """Root safe release-identity endpoint."""
    from backend.api.v1.health import get_release_info

    return get_release_info()


@app.get("/metrics", tags=["Observability"], include_in_schema=True)
def get_prometheus_metrics(
    authorization: str | None = Header(default=None),
    x_metrics_token: str | None = Header(default=None),
) -> Response:
    """Prometheus exposition endpoint, guarded in production by token or admin JWT."""
    if settings.is_production:
        if settings.METRICS_AUTH_TOKEN and x_metrics_token:
            if hmac.compare_digest(x_metrics_token, settings.METRICS_AUTH_TOKEN):
                return generate_prometheus_response()
        if authorization and authorization.lower().startswith("bearer "):
            from backend.core.security import decode_token

            token = authorization.split(" ", 1)[1].strip()
            try:
                payload = decode_token(token)
            except Exception as exc:
                raise HTTPException(status_code=401, detail="Invalid authentication token.") from exc
            if payload.get("role") in {"admin", "hospital_admin"}:
                return generate_prometheus_response()
            raise HTTPException(status_code=403, detail="Administrative role required for metrics.")
        raise HTTPException(status_code=401, detail="Metrics authentication required in production.")
    return generate_prometheus_response()
