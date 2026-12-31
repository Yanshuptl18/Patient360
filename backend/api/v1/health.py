"""System health and diagnostic probes."""

import os
import time
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Response
from pydantic import BaseModel

from backend.core.config import settings
from backend.core.database import check_database_connection

router = APIRouter()

APP_START_TIME = time.time()


class ComponentHealth(BaseModel):
    status: str
    latency_ms: int
    message: str
    availability: str = "available"  # available | degraded | unavailable | not_configured


class HealthResponse(BaseModel):
    status: str
    environment: str
    version: str
    uptime_seconds: int
    timestamp: str
    components: dict[str, ComponentHealth]


def check_weaviate_health() -> tuple[bool, int, str]:
    """Checks Weaviate Cloud connectivity or active vector store instance."""
    start = time.perf_counter()

    if settings.is_production:
        try:
            from backend.vector.weaviate_store import get_weaviate_vector_store

            store = get_weaviate_vector_store()
            stats = store.get_collection_stats()
            latency_ms = max(1, int((time.perf_counter() - start) * 1000))
            if stats.get("status") == "UP":
                return True, latency_ms, f"Configured Weaviate collection ready ({stats.get('vectors_count', 0)} vectors)"
            return False, latency_ms, "Configured Weaviate collection is unavailable"
        except Exception as exc:
            latency_ms = max(1, int((time.perf_counter() - start) * 1000))
            return False, latency_ms, f"Configured Weaviate unavailable: {type(exc).__name__}"

    # Fast path: Check active vector store singleton first if embedded
    try:
        from backend.vector.weaviate_store import get_weaviate_vector_store

        store = get_weaviate_vector_store()
        stats = store.get_collection_stats()
        latency_ms = max(1, int((time.perf_counter() - start) * 1000))
        if stats.get("status") != "UP":
            return False, latency_ms, "Weaviate vector engine is unavailable"
        return True, latency_ms, f"Weaviate vector engine ready ({stats.get('vectors_count', 0)} vectors)"
    except Exception as exc:
        latency_ms = max(1, int((time.perf_counter() - start) * 1000))
        return False, latency_ms, f"Weaviate vector engine error: {str(exc)[:80]}"


def check_storage_health() -> tuple[bool, int, str]:
    """Checks that the configured document storage backend is accessible and writeable."""
    start = time.perf_counter()
    try:
        if settings.STORAGE_MODE == "object_storage":
            from backend.documents.storage import (
                ObjectStorageProvider,
                is_object_storage_configured,
            )

            if not is_object_storage_configured():
                return (
                    False,
                    0,
                    "Durable object storage is not configured (missing OBJECT_STORAGE_* credentials).",
                )
            provider = ObjectStorageProvider()
            return provider.check_health()

        storage_dir = settings.storage_path
        if settings.is_production and settings.STORAGE_MODE == "persistent":
            persistent_root = Path("/var/data").resolve()
            if not storage_dir.is_relative_to(persistent_root) or storage_dir == persistent_root:
                return False, 0, "Production document storage is not on the attached persistent disk"
            if not os.path.ismount(persistent_root):
                return False, 0, "Render persistent disk is not mounted at /var/data"

        storage_dir.mkdir(parents=True, exist_ok=True)
        test_file = storage_dir / f".probe_check_{os.getpid()}_{time.monotonic_ns()}.tmp"
        try:
            test_file.write_text("probe")
        finally:
            test_file.unlink(missing_ok=True)
        latency_ms = int((time.perf_counter() - start) * 1000)

        if settings.is_production and settings.STORAGE_MODE != "persistent":
            # Ephemeral storage is writable but NOT durable. It is only reported as usable when
            # the zero-cost demo explicitly acknowledges the trade-off; the message always says
            # so, and it is never described as persistent.
            if settings.EPHEMERAL_STORAGE_ACKNOWLEDGED:
                return (
                    True,
                    latency_ms,
                    "Ephemeral document storage is writable but NOT durable across restarts; "
                    "user uploads may disappear and curated demo documents are restored at startup.",
                )
            return (
                False,
                latency_ms,
                "Ephemeral document storage is active (not durable across restarts). "
                "Attach a persistent disk, configure OBJECT_STORAGE_*, or set "
                "EPHEMERAL_STORAGE_ACKNOWLEDGED=true only for a zero-cost demo.",
            )

        if settings.is_production:
            return True, latency_ms, "Persistent document storage is writable"
        return True, latency_ms, "Local storage is writable"
    except Exception as exc:
        latency_ms = int((time.perf_counter() - start) * 1000)
        return False, latency_ms, f"Storage write check failed: {str(exc)[:80]}"


def check_ocr_health() -> tuple[bool, int, str]:
    """Probes Tesseract OCR binary availability without altering system state."""
    from backend.ingestion.ocr import get_ocr_health

    return get_ocr_health()


_last_llm_check_time = 0.0
_last_llm_check_result: tuple[bool, int, str] | None = None


def check_llm_health() -> tuple[bool, int, str]:
    """Checks configured LLM provider connectivity (Gemini, Ollama, or Mock), cached for 30s."""
    global _last_llm_check_time, _last_llm_check_result
    now = time.time()
    if _last_llm_check_result is not None and (now - _last_llm_check_time) < 30.0:
        return _last_llm_check_result

    try:
        from backend.rag.llm import get_llm_provider

        provider = get_llm_provider()
        res = provider.check_health()
        _last_llm_check_result = res
        _last_llm_check_time = now
        return res
    except Exception as exc:
        return False, 0, f"LLM provider error: {exc}"


def check_ingestion_queue_health() -> tuple[bool, int, str]:
    """Checks the background ingestion jobs queue and dead letter count."""
    start = time.perf_counter()
    try:
        from backend.core.database import SessionLocal
        from backend.models.job import IngestionJob

        db = SessionLocal()
        try:
            pending_count = (
                db.query(IngestionJob).filter(IngestionJob.status.in_(["queued", "processing"])).count()
            )
            dead_letter_count = (
                db.query(IngestionJob).filter(IngestionJob.status == "dead_letter").count()
            )
            latency_ms = max(1, int((time.perf_counter() - start) * 1000))
            if dead_letter_count > 0:
                return True, latency_ms, f"Queue active ({pending_count} in flight, {dead_letter_count} dead-lettered)"
            return True, latency_ms, f"Queue healthy ({pending_count} in flight, 0 dead-letter)"
        finally:
            db.close()
    except Exception as exc:
        latency_ms = int((time.perf_counter() - start) * 1000)
        return False, latency_ms, f"Ingestion queue check failed: {str(exc)[:80]}"


@router.get("", response_model=HealthResponse)
@router.get("/ready", response_model=HealthResponse)
def get_health(response: Response) -> HealthResponse:
    """
    Comprehensive system health probe assessing:
    - PostgreSQL connection
    - Weaviate vector database liveness
    - Local document storage filesystem writeability
    - Configured LLM provider connectivity
    - Background ingestion job queue status
    """
    db_ok, db_lat, db_msg = check_database_connection()
    weaviate_ok, weaviate_lat, weaviate_msg = check_weaviate_health()
    st_ok, st_lat, st_msg = check_storage_health()
    ocr_ok, ocr_lat, ocr_msg = check_ocr_health()
    llm_ok, llm_lat, llm_msg = check_llm_health()
    iq_ok, iq_lat, iq_msg = check_ingestion_queue_health()

    if not st_ok:
        st_avail = "not_configured" if "not configured" in st_msg.lower() else "unavailable"
    elif settings.is_production and settings.STORAGE_MODE == "ephemeral":
        st_avail = "degraded"
    else:
        st_avail = "available"

    llm_avail = (
        "available"
        if llm_ok
        else ("not_configured" if "not configured" in llm_msg.lower() else "unavailable")
    )

    components = {
        "api": ComponentHealth(
            status="UP",
            latency_ms=0,
            message=f"{settings.PROJECT_NAME} v{settings.VERSION} responding",
            availability="available",
        ),
        "database": ComponentHealth(
            status="UP" if db_ok else "DOWN",
            latency_ms=db_lat,
            message=db_msg,
            availability="available" if db_ok else "unavailable",
        ),
        "vector_store": ComponentHealth(
            status="UP" if weaviate_ok else "DOWN",
            latency_ms=weaviate_lat,
            message=weaviate_msg,
            availability="available" if weaviate_ok else "unavailable",
        ),
        "storage": ComponentHealth(
            status="UP" if st_ok else "DOWN",
            latency_ms=st_lat,
            message=st_msg,
            availability=st_avail,
        ),
        "ocr": ComponentHealth(
            status="UP" if ocr_ok else "DOWN",
            latency_ms=ocr_lat,
            message=ocr_msg,
            availability="available" if ocr_ok else "unavailable",
        ),
        "llm_provider": ComponentHealth(
            status="UP" if llm_ok else "DOWN",
            latency_ms=llm_lat,
            message=llm_msg,
            availability=llm_avail,
        ),
        "ingestion_queue": ComponentHealth(
            status="UP" if iq_ok else "DOWN",
            latency_ms=iq_lat,
            message=iq_msg,
            availability=(
                "degraded"
                if iq_ok and "dead-lettered" in iq_msg
                else ("available" if iq_ok else "unavailable")
            ),
        ),
    }

    core_healthy = db_ok and weaviate_ok and st_ok and iq_ok
    if core_healthy and llm_ok:
        overall_status = "HEALTHY"
    elif db_ok or weaviate_ok or st_ok:
        overall_status = "DEGRADED"
    else:
        overall_status = "UNHEALTHY"

    if overall_status != "HEALTHY":
        response.status_code = 503

    return HealthResponse(
        status=overall_status,
        environment=settings.ENVIRONMENT,
        version=settings.VERSION,
        uptime_seconds=int(time.time() - APP_START_TIME),
        timestamp=datetime.now(UTC).isoformat(),
        components=components,
    )


@router.get("/live")
def get_liveness() -> dict[str, str]:
    """Reports process liveness without probing external dependencies."""
    return {"status": "OK", "version": settings.VERSION}


@router.get("/release")
def get_release_info() -> dict[str, str | bool]:
    """Safe release-identity endpoint exposing non-secret build metadata and active backends."""
    from backend.documents.storage import is_object_storage_configured
    from backend.ingestion.ocr import is_tesseract_available

    db_backend = "sqlite" if settings.DATABASE_URL.lower().startswith("sqlite") else "postgresql"
    durable_storage = settings.STORAGE_MODE == "persistent" or (
        settings.STORAGE_MODE == "object_storage" and is_object_storage_configured()
    )
    storage_provider = (
        settings.OBJECT_STORAGE_PROVIDER
        if settings.STORAGE_MODE == "object_storage"
        else ("persistent_disk" if settings.STORAGE_MODE == "persistent" else "ephemeral_local")
    )
    return {
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "git_commit_sha": settings.GIT_COMMIT_SHA or os.getenv("RENDER_GIT_COMMIT", "unknown"),
        "database_backend": db_backend,
        "storage_mode": settings.STORAGE_MODE,
        "storage_provider": storage_provider,
        "durable_storage_configured": durable_storage,
        "llm_provider": settings.LLM_PROVIDER,
        "llm_model": settings.GEMINI_MODEL if settings.LLM_PROVIDER == "gemini" else settings.OLLAMA_MODEL,
        "ocr_tesseract_available": is_tesseract_available(),
    }
