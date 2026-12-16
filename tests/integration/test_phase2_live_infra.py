"""Phase 2 tests: explicit fallback enforcement (offline) and live Postgres/Qdrant verification (opt-in)."""

import os
import uuid
from unittest.mock import patch

import pytest
from qdrant_client.models import PointStruct
from sqlalchemy import text

from backend.auth.service import get_user_by_email
from backend.core.config import Settings, settings
from backend.core.database import _create_robust_engine
from backend.core.exceptions import Patient360Exception
from backend.models.patient import Patient
from backend.patients.service import check_user_patient_access
from backend.vector.embeddings import get_embedding_provider
from backend.vector.store import QdrantVectorStore

LIVE_INFRA_ENABLED = os.environ.get("RUN_LIVE_INFRA_TESTS") == "1"


def test_dev_db_fallback_disabled_raises_on_unreachable_db() -> None:
    """When ALLOW_DEV_FALLBACKS=False in development, unreachable Postgres must fail loudly."""
    with (
        patch.object(settings, "ENVIRONMENT", "development"),
        patch.object(settings, "ALLOW_DEV_FALLBACKS", False),
        patch.object(
            settings,
            "DATABASE_URL",
            "postgresql+psycopg2://invalid:invalid@127.0.0.1:59999/nonexistent",
        ),
    ):
        with pytest.raises(RuntimeError, match="application startup is blocked"):
            _create_robust_engine()


def test_dev_qdrant_fallback_disabled_raises_on_unreachable_qdrant() -> None:
    """When ALLOW_DEV_FALLBACKS=False in development, unreachable Qdrant must fail loudly."""
    with (
        patch.object(settings, "ENVIRONMENT", "development"),
        patch.object(settings, "ALLOW_DEV_FALLBACKS", False),
        patch.object(settings, "QDRANT_URL", ""),
        patch.object(settings, "QDRANT_HOST", "127.0.0.1"),
        patch.object(settings, "QDRANT_PORT", 59998),
    ):
        with pytest.raises(Patient360Exception, match="application startup is blocked"):
            QdrantVectorStore(collection_name="patient360_unreachable_test")


def test_production_settings_reject_allow_dev_fallbacks() -> None:
    """Production configuration validator must reject ALLOW_DEV_FALLBACKS=True."""
    with pytest.raises(ValueError, match="ALLOW_DEV_FALLBACKS"):
        Settings(
            ENVIRONMENT="production",
            DEBUG=False,
            DEMO_MODE=False,
            ALLOW_DEV_FALLBACKS=True,
            SECRET_KEY="x" * 40,
            DATABASE_URL="postgresql+psycopg2://u:p@localhost:5432/db",
            QDRANT_URL="https://qdrant.example.com:6333",
            QDRANT_API_KEY="qdrant-key",
            CORS_ORIGINS=["https://patient360.example.com"],
            STORAGE_MODE="ephemeral",
            STORAGE_LOCAL_PATH="/tmp/patient360_documents",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="gemini-key",
        )


@pytest.mark.skipif(not LIVE_INFRA_ENABLED, reason="Live infrastructure tests require RUN_LIVE_INFRA_TESTS=1")
def test_live_postgres_connectivity_and_crud_isolation() -> None:
    """Verifies real local PostgreSQL connectivity, seeded records, CRUD, and patient isolation."""
    from pathlib import Path

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    env_kv: dict[str, str] = {}
    for line in Path(".env").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.strip().startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            env_kv[k.strip()] = v.strip().strip('"').strip("'")

    db_url = env_kv.get("DATABASE_URL", "")
    assert db_url.startswith("postgresql")
    assert "localhost:5433" in db_url

    live_engine = create_engine(db_url, pool_pre_ping=True)
    LiveSession = sessionmaker(autocommit=False, autoflush=False, bind=live_engine)

    with live_engine.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar() == 1

    db = LiveSession()
    try:
        admin_user = get_user_by_email(db, "admin@patient360.org")
        patient_user = get_user_by_email(db, "patient@patient360.org")
        assert admin_user is not None
        assert patient_user is not None

        # Verify CRUD + isolation on a temporary synthetic patient record
        from datetime import date

        temp_mrn = f"SYNTH-TEST-{uuid.uuid4().hex[:8].upper()}"
        temp_patient = Patient(
            mrn_synthetic=temp_mrn,
            first_name="Test",
            last_name="Isolation",
            date_of_birth=date(1980, 1, 1),
            gender="female",
            primary_condition="Synthetic Verification",
        )
        db.add(temp_patient)
        db.commit()
        db.refresh(temp_patient)

        try:
            assert check_user_patient_access(db, admin_user, temp_patient.id) is True
            assert check_user_patient_access(db, patient_user, temp_patient.id) is False
        finally:
            db.delete(temp_patient)
            db.commit()
    finally:
        db.close()
        live_engine.dispose()


@pytest.mark.skipif(not LIVE_INFRA_ENABLED, reason="Live infrastructure tests require RUN_LIVE_INFRA_TESTS=1")
def test_live_qdrant_and_fastembed_roundtrip() -> None:
    """Verifies real local Qdrant (localhost:6333) + FastEmbed 384-dim insert, retrieve, and delete."""
    live_settings = Settings(_env_file=".env")
    embedder = get_embedding_provider()
    vec = embedder.embed_query("Synthetic renal function eGFR assessment")
    assert len(vec) == 384

    with (
        patch.object(settings, "ENVIRONMENT", "development"),
        patch.object(settings, "ALLOW_DEV_FALLBACKS", False),
        patch.object(settings, "QDRANT_URL", live_settings.QDRANT_URL),
        patch.object(settings, "QDRANT_HOST", live_settings.QDRANT_HOST),
        patch.object(settings, "QDRANT_PORT", live_settings.QDRANT_PORT),
    ):
        temp_collection = f"patient360_live_test_{uuid.uuid4().hex[:8]}"
        store = QdrantVectorStore(collection_name=temp_collection, embedder=embedder)
        assert store.is_embedded is False

        point_id = str(uuid.uuid4())
        try:
            store.client.upsert(
                collection_name=temp_collection,
                points=[
                    PointStruct(
                        id=point_id,
                        vector=vec,
                        payload={"patient_id": "synth-live-test", "content": "eGFR 48 mL/min"},
                    )
                ],
            )
            results = store.client.query_points(
                collection_name=temp_collection,
                query=vec,
                limit=1,
            ).points
            assert len(results) == 1
            assert str(results[0].id) == point_id

            store.client.delete(collection_name=temp_collection, points_selector=[point_id])
            remaining = store.client.retrieve(collection_name=temp_collection, ids=[point_id])
            assert len(remaining) == 0
        finally:
            store.client.delete_collection(temp_collection)
