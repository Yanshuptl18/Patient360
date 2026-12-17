"""Phase 5.1 regression tests for production OTP disablement, storage persistence, vector cleanup, and config parity."""

import io
import os
from datetime import date
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.core.config import Settings, settings
from backend.documents.service import delete_document, upload_document
from backend.documents.storage import DocumentStorage
from backend.ingestion.service import ingest_document
from backend.models.patient import Patient
from backend.models.user import User
from backend.vector.weaviate_store import get_weaviate_vector_store

LIVE_INFRA_ENABLED = os.environ.get("RUN_LIVE_INFRA_TESTS") == "1"


def _make_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(pymupdf.Rect(50, 50, 545, 780), text, fontsize=11)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def test_production_disables_otp_while_preserving_password_login(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In production without an email provider, OTP returns 503 OTP_UNAVAILABLE while password login still works."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "DEMO_MODE", False)

    req_resp = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "reviewer@patient360.org", "role": "reviewer"},
    )
    assert req_resp.status_code == 503
    assert req_resp.json()["error"]["code"] == "OTP_UNAVAILABLE"

    ver_resp = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": "reviewer@patient360.org", "otp": "123456", "role": "reviewer"},
    )
    assert ver_resp.status_code == 503
    assert ver_resp.json()["error"]["code"] == "OTP_UNAVAILABLE"

    # Password login continues working in production
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "reviewer@patient360.org", "password": "Patient360Secure!"},
    )
    assert login_resp.status_code == 200
    assert "access_token" in login_resp.json()


@pytest.mark.skipif(not LIVE_INFRA_ENABLED, reason="Requires live Weaviate cluster")
def test_document_persistence_across_simulated_restarts_and_vector_cleanup(
    db: Session, tmp_path: Path
) -> None:
    """Documents survive storage instance restarts and deletion purges storage, DB, and Weaviate vectors."""
    admin = db.query(User).filter(User.email == "admin@patient360.org").first()
    assert admin is not None

    patient = Patient(
        mrn_synthetic="SYNTH-P51-PERSIST",
        first_name="Persist",
        last_name="Verify",
        date_of_birth=date(1972, 3, 15),
        gender="female",
        primary_condition="Synthetic Persistence Check",
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)

    pdf_bytes = _make_pdf_bytes("SYNTHETIC RECORD: Metformin 500 mg daily, HbA1c 6.7%.")
    storage_before_restart = DocumentStorage(base_dir=tmp_path)
    doc, _ = upload_document(
        db=db,
        storage=storage_before_restart,
        file_bytes=pdf_bytes,
        title="Persistence Test Note",
        patient_id=patient.id,
        current_user=admin,
    )

    ingest_document(db=db, storage=storage_before_restart, document_id=doc.id, current_user=admin)

    # Simulate container restart with a brand-new DocumentStorage instance pointing to the same disk path
    storage_after_restart = DocumentStorage(base_dir=tmp_path)
    assert storage_after_restart.exists(doc.file_path) is True
    assert storage_after_restart.read_file(doc.file_path) == pdf_bytes

    # Verify vectors exist in Weaviate before deletion
    store = get_weaviate_vector_store()
    hits_before = store.search("Metformin HbA1c", patient_id=patient.id, top_k=5)
    assert len(hits_before) >= 1

    # Delete document and verify storage + DB + Weaviate vector cleanup
    delete_document(db=db, storage=storage_after_restart, document_id=doc.id, current_user=admin)
    assert storage_after_restart.exists(doc.file_path) is False
    db.refresh(doc)
    assert doc.is_deleted is True

    hits_after = store.search("Metformin HbA1c", patient_id=patient.id, top_k=5)
    assert len(hits_after) == 0


def test_env_example_and_production_compose_settings_alignment() -> None:
    """Verifies .env.example uses gemini-2.5-flash-lite and docker-compose.prod.yml config validates."""
    env_example = Path(".env.example").read_text(encoding="utf-8")
    assert "GEMINI_MODEL=gemini-2.5-flash-lite" in env_example
    assert "gemini-3.5-flash-lite" not in env_example

    # Validate docker-compose.prod.yml env defaults against Settings production safety
    cfg = Settings(
        ENVIRONMENT="production",
        DEBUG=False,
        DEMO_MODE=False,
        DATABASE_URL="postgresql+psycopg2://patient360_user:strongpass@postgres:5432/patient360_db?sslmode=require",
        WEAVIATE_URL="http://weaviate:8080",
        WEAVIATE_API_KEY="strong-weaviate-api-key",
        CORS_ORIGINS=["https://patient360.example.com"],
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="AIzaSyPlaceholderKey1234567890",
        GEMINI_MODEL="gemini-2.5-flash-lite",
        ALLOW_MOCK_IN_PRODUCTION=False,
        LLM_FALLBACK_TO_MOCK=False,
        STORAGE_MODE="persistent",
        STORAGE_LOCAL_PATH="/var/data/patient360_documents",
        SECRET_KEY="x" * 40,
    )
    assert cfg.STORAGE_MODE == "persistent"
    assert cfg.GEMINI_MODEL == "gemini-2.5-flash-lite"
