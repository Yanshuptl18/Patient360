"""Patient360: FastAPI Application Entrypoint."""

import hmac
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware

import backend.models  # noqa: F401 (register models with Base)
from backend.api.v1 import api_router
from backend.core.config import settings
from backend.core.database import Base, SessionLocal, engine
from backend.core.exceptions import register_exception_handlers
from backend.core.logging import setup_logging
from backend.core.metrics import MetricsMiddleware, generate_prometheus_response

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager for startup and shutdown hooks."""
    setup_logging(debug=settings.DEBUG)
    logger.info(f"Starting {settings.PROJECT_NAME} v{settings.VERSION} [{settings.ENVIRONMENT}]")

    if settings.STORAGE_MODE == "ephemeral":
        logger.warning(
            "STORAGE_MODE=ephemeral: uploaded PDF binaries are stored on the local filesystem and "
            "will be lost on container restart or redeploy. Do not treat this as persistent storage."
        )
        try:
            settings.storage_path.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            logger.warning("Could not initialize ephemeral storage directory at startup: %s", type(exc).__name__)
    else:
        logger.info(
            "Document storage mode: persistent at %s (the mounted volume must be durable).",
            settings.STORAGE_LOCAL_PATH,
        )
        if not settings.is_production:
            try:
                settings.storage_path.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                logger.warning("Could not initialize local storage directory at startup: %s", type(exc).__name__)

    if settings.is_production:
        logger.info("Skipping automatic schema creation in production; schema changes must use reviewed Alembic migrations.")
    else:
        try:
            Base.metadata.create_all(bind=engine)
            logger.info("Database tables initialized successfully.")
        except Exception as exc:
            logger.warning("Could not automatically initialize database tables: %s", type(exc).__name__)

    # Reconcile ingestion jobs orphaned by a previous process crash/restart. This is best-effort:
    # a transient database outage must not prevent the application from starting. Recovery is
    # lease-aware: a still-valid lease may belong to another live instance, so only expired
    # leases (and stale lease-less legacy rows) are failed here. This is safe to run from every
    # instance of a horizontally scaled deployment.
    try:
        from backend.jobs.service import recover_stale_jobs

        with SessionLocal() as recovery_db:
            recovered_jobs = recover_stale_jobs(recovery_db)
        if recovered_jobs:
            logger.warning("Marked %d interrupted ingestion job(s) as failed at startup.", recovered_jobs)
    except Exception as exc:
        logger.warning("Could not reconcile interrupted ingestion jobs at startup: %s", type(exc).__name__)

    # Zero-cost demo (Render Free, ephemeral storage): re-copy the curated synthetic PDFs
    # and re-synchronize Weaviate from SQL when needed. Only runs on an explicitly enabled
    # demo deployment, is fully idempotent, and never deletes or overwrites data.
    if settings.DEMO_ACCOUNTS_ENABLED:
        try:
            from backend.demo.restore import restore_demo_assets

            with SessionLocal() as demo_db:
                demo_summary = restore_demo_assets(demo_db)
            logger.info("Demo asset restoration summary: %s", demo_summary)
        except Exception as exc:
            logger.warning("Could not restore demo assets at startup: %s", type(exc).__name__)

    yield
    try:
        from backend.vector.weaviate_store import WeaviateVectorStore

        WeaviateVectorStore.close_instance()
    except Exception as exc:
        logger.warning("Failed to close Weaviate client cleanly: %s", type(exc).__name__)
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

_DOCS_PATH_PREFIXES = (
    f"{settings.API_V1_STR}/docs",
    f"{settings.API_V1_STR}/redoc",
    f"{settings.API_V1_STR}/openapi.json",
)


@app.middleware("http")
async def add_security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Adds baseline security headers to every API response.

    API payloads are JSON (or Prometheus text), so a locked-down CSP is safe. Swagger/Redoc
    load CDN assets and are therefore exempt from the CSP header. HSTS is only emitted in
    production and is ignored by browsers outside HTTPS.
    """
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    if not request.url.path.startswith(_DOCS_PATH_PREFIXES):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
    if settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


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
            from sqlalchemy.exc import SQLAlchemyError

            from backend.auth.revocation import is_token_or_session_revoked
            from backend.core.exceptions import Patient360Exception
            from backend.core.security import decode_token

            token = authorization.split(" ", 1)[1].strip()
            try:
                payload = decode_token(token, expected_type="access")
            except Patient360Exception as exc:
                raise HTTPException(status_code=401, detail="Invalid authentication token.") from exc

            try:
                with SessionLocal() as metrics_db:
                    revoked = is_token_or_session_revoked(metrics_db, payload)
            except SQLAlchemyError as exc:
                raise HTTPException(
                    status_code=503,
                    detail="Metrics authorization is temporarily unavailable.",
                ) from exc
            if revoked:
                raise HTTPException(status_code=401, detail="Authentication token has been revoked.")

            if payload.get("role") in {"admin", "hospital_admin"}:
                return generate_prometheus_response()
            raise HTTPException(status_code=403, detail="Administrative role required for metrics.")
        raise HTTPException(status_code=401, detail="Metrics authentication required in production.")
    return generate_prometheus_response()
