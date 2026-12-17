"""Phase 2 tests: explicit fallback enforcement (offline) and live Postgres/Weaviate verification (opt-in)."""

import os
import uuid
from unittest.mock import patch

import pytest
from sqlalchemy import text

from backend.auth.service import get_user_by_email
from backend.core.config import Settings, settings
from backend.core.database import _create_robust_engine
from backend.core.exceptions import Patient360Exception
from backend.models.patient import Patient
from backend.patients.service import check_user_patient_access
from backend.vector.embeddings import get_embedding_provider
from backend.vector.weaviate_store import WeaviateVectorStore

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


def test_dev_weaviate_fallback_disabled_raises_on_unreachable_weaviate() -> None:
    """When ALLOW_DEV_FALLBACKS=False in development, unreachable Weaviate must fail loudly."""
    with (
        patch.object(settings, "ENVIRONMENT", "development"),
        patch.object(settings, "ALLOW_DEV_FALLBACKS", False),
        patch.object(settings, "WEAVIATE_URL", ""),
        patch.object(settings, "WEAVIATE_HOST", "127.0.0.1"),
        patch.object(settings, "WEAVIATE_PORT", 59998),
    ):
        with pytest.raises(Patient360Exception, match="application startup is blocked"):
            WeaviateVectorStore(collection_name="patient360_unreachable_test")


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
            WEAVIATE_URL="https://weaviate.example.cloud",
            WEAVIATE_API_KEY="weaviate-key",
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
def test_live_weaviate_and_fastembed_roundtrip() -> None:
    """Verifies live Weaviate Cloud + FastEmbed 384-dim insert, retrieve, and delete."""
    from backend.vector.weaviate_store import get_weaviate_vector_store

    embedder = get_embedding_provider()
    vec = embedder.embed_query("Synthetic renal function eGFR assessment")
    assert len(vec) == 384

    with (
        patch.object(settings, "ENVIRONMENT", "development"),
        patch.object(settings, "ALLOW_DEV_FALLBACKS", False),
        patch.object(settings, "WEAVIATE_URL", settings.WEAVIATE_URL),
        patch.object(settings, "WEAVIATE_API_KEY", settings.WEAVIATE_API_KEY),
    ):
        store = get_weaviate_vector_store()
        # Weaviate uses deterministic UUID5 IDs, so re-ingesting the same chunk_id is idempotent
        chunk_id = f"synth-live-test-{uuid.uuid4().hex[:8]}"
        try:
            # Insert a synthetic chunk
            from backend.models.chunk import DocumentChunk

            chunk = DocumentChunk(
                id=chunk_id,
                document_id="synth-live-doc",
                chunk_index=0,
                page_number=1,
                content="eGFR 48 mL/min",
                raw_content="eGFR 48 mL/min",
                token_count=4,
                metadata_json={
                    "patient_id": "synth-live-patient",
                    "doc_title": "Synthetic Lab Report",
                    "doc_type": "lab_report",
                    "doc_date": "2024-01-10",
                },
            )
            upserted = store.upsert_chunks([chunk])
            assert upserted == 1

            # Search for it
            results = store.search(query="eGFR assessment", patient_id="synth-live-patient", top_k=5)
            assert len(results) == 1
            assert results[0].chunk_id == chunk_id
            assert results[0].patient_id == "synth-live-patient"

            # Verify patient isolation - wrong patient returns nothing
            wrong_results = store.search(query="eGFR assessment", patient_id="wrong-patient", top_k=5)
            assert len(wrong_results) == 0

            # Delete by document + patient
            store.delete_document_chunks(document_id="synth-live-doc", patient_id="synth-live-patient")
            after_delete = store.search(query="eGFR assessment", patient_id="synth-live-patient", top_k=5)
            assert len(after_delete) == 0
        finally:
            # Clean up patient-level vectors
            try:
                store.delete_patient_chunks(patient_id="synth-live-patient")
            except Exception:
                pass
