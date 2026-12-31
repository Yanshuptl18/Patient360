"""SQLAlchemy engine, session management, and connectivity probes."""

import logging
import tempfile
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from backend.core.config import settings

logger = logging.getLogger(__name__)

# Base Declarative Model
Base = declarative_base()


def normalize_database_url(db_url: str) -> str:
    """Normalizes postgres:// and postgresql:// URLs to postgresql+psycopg2:// for SQLAlchemy 2.0."""
    cleaned = db_url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg2://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg2://" + cleaned[len("postgresql://") :]
    return cleaned


def _create_robust_engine() -> Engine:
    """Initializes a resilient SQLAlchemy engine with directory validation and fallbacks."""
    db_url = normalize_database_url(settings.DATABASE_URL)
    engine_kwargs: dict[str, Any] = {"echo": False}

    if db_url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
        if "///" in db_url and not db_url.endswith(":memory:"):
            db_path_str = db_url.split("///")[-1]
            try:
                p = Path(db_path_str).resolve()
                p.parent.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                logger.warning(f"Could not create database directory for {db_path_str}: {exc}")
    else:
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 10
        engine_kwargs["pool_recycle"] = 300
        engine_kwargs["pool_timeout"] = 10

    max_retries = 1 if db_url.startswith("sqlite") else max(1, settings.DB_CONNECT_MAX_RETRIES)
    base_delay = max(0.05, settings.DB_CONNECT_RETRY_BASE_SECONDS)
    last_err: Exception | None = None

    for attempt in range(1, max_retries + 1):
        try:
            eng = create_engine(db_url, **engine_kwargs)
            with eng.connect() as conn:
                conn.execute(text("SELECT 1"))
            return eng
        except Exception as err:
            last_err = err
            if attempt < max_retries:
                sleep_seconds = min(5.0, base_delay * (2 ** (attempt - 1)))
                logger.warning(
                    "Database connection attempt %d/%d failed (%s); retrying in %.2fs.",
                    attempt,
                    max_retries,
                    type(err).__name__,
                    sleep_seconds,
                )
                time.sleep(sleep_seconds)

    conn_err = last_err or RuntimeError("Database connection failed.")
    if settings.is_production:
        logger.error("Production database connection failed after %d attempt(s); refusing fallback.", max_retries)
        raise RuntimeError("Production PostgreSQL connection failed; application startup is blocked.") from conn_err
    if not (settings.is_testing or settings.ALLOW_DEV_FALLBACKS):
        logger.error(
            "Configured database connection failed and ALLOW_DEV_FALLBACKS is false; "
            "refusing silent SQLite fallback."
        )
        raise RuntimeError("Configured database connection failed; application startup is blocked.") from conn_err

    from backend.audit.sanitizer import sanitize_text

    safe_target = db_url.split("@")[-1] if "@" in db_url else db_url
    safe_err = sanitize_text(str(conn_err))
    logger.warning(
        f"Configured database ({safe_target}) initialization failed: {safe_err}. "
        "Engaging writeable local SQLite fallback."
    )
    fallback_path = Path(tempfile.gettempdir()) / "patient360_runtime.db"
    try:
        fallback_url = f"sqlite:///{fallback_path.as_posix()}"
        eng = create_engine(fallback_url, connect_args={"check_same_thread": False})
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info(f"Connected to fallback database at {fallback_url}")
        return eng
    except Exception as fallback_err:
        logger.error(f"Fallback SQLite failed ({fallback_err}), using in-memory SQLite.")
        return create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})


engine = _create_robust_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency for yielding transactional database sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> tuple[bool, int, str]:
    """
    Checks database health via a lightweight SELECT 1 query.
    Returns: (is_healthy, latency_ms, status_message)
    """
    start = time.perf_counter()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        latency_ms = max(1, int((time.perf_counter() - start) * 1000))
        dialect_name = engine.dialect.name
        return True, latency_ms, f"{dialect_name.capitalize()} database connected and operational"
    except Exception as exc:
        latency_ms = int((time.perf_counter() - start) * 1000)
        logger.warning(f"Database connection check failed: {exc}")
        return False, latency_ms, f"Connection failed: {str(exc)[:100]}"
