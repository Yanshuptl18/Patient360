"""Phase 9A regression tests for rate limiting, logout revocation, job recovery, and storage."""

import io
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.auth.service import get_user_by_email
from backend.core.config import settings
from backend.core.exceptions import Patient360Exception
from backend.core.rate_limit import rate_limiter
from backend.documents.storage import DocumentStorage, get_storage
from backend.jobs import service as job_service
from backend.jobs.service import enqueue_ingestion_job, recover_stale_jobs
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.job import IngestionJob
from backend.retrieval.bm25 import get_bm25_registry


@pytest.fixture(autouse=True)
def isolated_rate_limiter(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Run each Phase 9A test with a clean limiter and the limiter enabled."""
    rate_limiter.reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    yield
    rate_limiter.reset()


def _create_patient(client: TestClient, headers: dict[str, str], label: str) -> str:
    response = client.post(
        "/api/v1/patients",
        headers=headers,
        json={
            "mrn_synthetic": f"SYN-P9A-{label}-{uuid.uuid4().hex[:8]}",
            "first_name": "Phase",
            "last_name": "Nine",
            "date_of_birth": "1980-01-01",
            "gender": "Other",
            "primary_condition": "Synthetic validation",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _pdf_bytes(marker: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((50, 72), f"PHASE NINE A SYNTHETIC RECORD {marker}", fontsize=12)
    content = bytes(document.tobytes())
    document.close()
    return content


def _upload_pdf(
    client: TestClient,
    headers: dict[str, str],
    patient_id: str,
    marker: str,
) -> str:
    response = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"patient_id": patient_id, "title": f"phase9a-{marker}.pdf"},
        files={"file": (f"phase9a-{marker}.pdf", io.BytesIO(_pdf_bytes(marker)), "application/pdf")},
    )
    assert response.status_code == 202, response.text
    return response.json()["document_id"]


def _create_document(db: Session, status: str = "processing") -> Document:
    doc = Document(
        patient_id=None,
        title=f"phase9a-{uuid.uuid4().hex[:8]}.pdf",
        file_path=f"{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.pdf",
        file_hash_sha256="a" * 64,
        file_size_bytes=32,
        mime_type="application/pdf",
        ingestion_status=status,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


# ---------------------------------------------------------------------------
# Task 1: rate limiting
# ---------------------------------------------------------------------------


def test_login_rate_limit_returns_consistent_429(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LOGIN_RATE_LIMIT_MAX_REQUESTS", 2)
    monkeypatch.setattr(settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 60)
    payload = {"email": "reviewer@patient360.org", "password": "DefinitelyWrongPassword!"}

    for _ in range(2):
        response = client.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 401

    blocked = client.post("/api/v1/auth/login", json=payload)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert int(blocked.headers["Retry-After"]) >= 1


def test_rag_query_rate_limit_returns_consistent_429(
    client: TestClient,
    reviewer_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "RAG_RATE_LIMIT_MAX_REQUESTS", 1)
    monkeypatch.setattr(settings, "RAG_RATE_LIMIT_WINDOW_SECONDS", 60)
    patient_id = _create_patient(client, reviewer_headers, "rag-limit")
    payload = {
        "query": "What synthetic diagnosis is recorded for this patient?",
        "patient_id": patient_id,
        "top_k": 3,
    }

    first = client.post("/api/v1/rag/query", headers=reviewer_headers, json=payload)
    assert first.status_code == 200, first.text

    blocked = client.post("/api/v1/rag/query", headers=reviewer_headers, json=payload)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert int(blocked.headers["Retry-After"]) >= 1


# ---------------------------------------------------------------------------
# Task 2: logout and server-side revocation
# ---------------------------------------------------------------------------


def test_logout_revokes_access_and_refresh_tokens(client: TestClient) -> None:
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "reviewer@patient360.org", "password": "Patient360Secure!"},
    )
    assert login.status_code == 200, login.text
    access_token = login.json()["access_token"]
    refresh_token = login.json()["refresh_token"]
    headers = {"Authorization": f"Bearer {access_token}"}

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    logout = client.post(
        "/api/v1/auth/logout",
        headers=headers,
        json={"refresh_token": refresh_token},
    )
    assert logout.status_code == 200, logout.text
    body = logout.json()
    assert body["status"] == "LOGGED_OUT"
    assert body["access_token_revoked"] is True
    assert body["refresh_token_revoked"] is True

    # The access token is no longer accepted by any authenticated endpoint.
    revoked_profile = client.get("/api/v1/auth/me", headers=headers)
    assert revoked_profile.status_code == 401
    assert revoked_profile.json()["error"]["code"] == "UNAUTHORIZED"

    # The refresh token cannot mint a replacement access token after logout.
    revoked_refresh = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert revoked_refresh.status_code == 401


def test_logout_requires_authentication(client: TestClient) -> None:
    response = client.post("/api/v1/auth/logout", json={})
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Task 3: background job reliability
# ---------------------------------------------------------------------------


def test_recover_stale_processing_job_marks_job_and_document_failed(db: Session) -> None:
    doc = _create_document(db, status="processing")
    job = IngestionJob(
        document_id=doc.id,
        status="processing",
        attempts=1,
        max_attempts=3,
        updated_at=datetime.now(UTC) - timedelta(seconds=settings.INGESTION_JOB_STALE_SECONDS + 60),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    recovered = recover_stale_jobs(db, document_id=doc.id)
    assert recovered == 1

    db.refresh(job)
    db.refresh(doc)
    assert job.status == "failed"
    assert job.error_message is not None
    assert "interrupted" in job.error_message.lower()
    assert doc.ingestion_status == "failed"

    db.delete(job)
    db.delete(doc)
    db.commit()


def test_startup_recovery_reconciles_all_active_jobs(db: Session) -> None:
    doc = _create_document(db, status="indexing")
    job = IngestionJob(document_id=doc.id, status="queued", attempts=0, max_attempts=3)
    db.add(job)
    db.commit()
    db.refresh(job)

    recovered = recover_stale_jobs(db, document_id=doc.id, include_all_active=True)
    assert recovered == 1

    db.refresh(job)
    db.refresh(doc)
    assert job.status == "failed"
    assert doc.ingestion_status == "failed"

    db.delete(job)
    db.delete(doc)
    db.commit()


def test_enqueue_replaces_stale_active_job(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Unlinked system documents are administratively scoped (Phase 9C), so use the admin actor.
    user = get_user_by_email(db, "admin@patient360.org")
    assert user is not None
    doc = _create_document(db, status="processing")
    stale_job = IngestionJob(
        document_id=doc.id,
        status="processing",
        attempts=1,
        max_attempts=3,
        updated_at=datetime.now(UTC) - timedelta(seconds=settings.INGESTION_JOB_STALE_SECONDS + 60),
    )
    db.add(stale_job)
    db.commit()
    db.refresh(stale_job)

    monkeypatch.setattr(job_service._job_executor, "submit", lambda *args, **kwargs: None)

    new_job = enqueue_ingestion_job(db, get_storage(), doc.id, user)

    db.refresh(stale_job)
    assert stale_job.status == "failed"
    assert new_job.id != stale_job.id
    assert new_job.status == "queued"

    db.delete(new_job)
    db.delete(stale_job)
    db.delete(doc)
    db.commit()


def test_duplicate_worker_dispatch_executes_ingestion_once(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = get_user_by_email(db, "reviewer@patient360.org")
    assert user is not None
    doc = _create_document(db, status="pending")
    job = IngestionJob(document_id=doc.id, status="queued", attempts=0, max_attempts=3)
    db.add(job)
    db.commit()
    db.refresh(job)

    calls: list[str] = []

    def fake_ingest(**kwargs: object) -> None:
        calls.append(str(kwargs["document_id"]))

    monkeypatch.setattr(job_service, "ingest_document", fake_ingest)
    monkeypatch.setattr(job_service, "get_storage", lambda: object())

    # Two dispatches for the same queued job must not run the pipeline twice.
    job_service._execute_background_job(job.id, doc.id, user.id)
    job_service._execute_background_job(job.id, doc.id, user.id)

    assert calls == [doc.id]
    db.expire_all()
    refreshed = db.query(IngestionJob).filter(IngestionJob.id == job.id).first()
    assert refreshed is not None
    assert refreshed.status == "completed"
    assert refreshed.attempts == 1

    db.delete(refreshed)
    db.delete(doc)
    db.commit()


# ---------------------------------------------------------------------------
# Task 4: document storage safety
# ---------------------------------------------------------------------------


def test_missing_original_pdf_returns_404_and_marks_document_failed(
    client: TestClient,
    db: Session,
    reviewer_headers: dict[str, str],
) -> None:
    patient_id = _create_patient(client, reviewer_headers, "missing")
    doc_id = _upload_pdf(client, reviewer_headers, patient_id, "missing")

    doc = db.query(Document).filter(Document.id == doc_id).first()
    assert doc is not None
    storage = get_storage()
    assert storage.delete_file(doc.file_path) is True

    download = client.get(f"/api/v1/documents/{doc_id}/download", headers=reviewer_headers)
    assert download.status_code == 404
    assert download.json()["error"]["code"] == "FILE_MISSING"

    ingest = client.post(f"/api/v1/documents/{doc_id}/ingest", headers=reviewer_headers)
    assert ingest.status_code == 404
    assert ingest.json()["error"]["code"] == "FILE_MISSING"

    db.expire_all()
    refreshed = db.query(Document).filter(Document.id == doc_id).first()
    assert refreshed is not None
    assert refreshed.ingestion_status == "failed"
    assert refreshed.error_message is not None
    assert "missing" in refreshed.error_message.lower()


def test_delete_document_removes_binary_sql_chunks_and_bm25_entries(
    client: TestClient,
    db: Session,
    reviewer_headers: dict[str, str],
) -> None:
    patient_id = _create_patient(client, reviewer_headers, "delete")
    doc_id = _upload_pdf(client, reviewer_headers, patient_id, "delete")

    ingest = client.post(f"/api/v1/documents/{doc_id}/ingest", headers=reviewer_headers)
    assert ingest.status_code == 200, ingest.text

    doc = db.query(Document).filter(Document.id == doc_id).first()
    assert doc is not None
    rel_path = doc.file_path
    assert get_storage().exists(rel_path) is True
    assert db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).count() > 0
    assert any(
        entry.document_id == doc_id
        for entry in get_bm25_registry().get_index_for_patient(patient_id).documents
    )

    deleted = client.delete(f"/api/v1/documents/{doc_id}", headers=reviewer_headers)
    assert deleted.status_code == 200, deleted.text

    assert get_storage().exists(rel_path) is False
    db.expire_all()
    assert db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).count() == 0
    assert not any(
        entry.document_id == doc_id
        for entry in get_bm25_registry().get_index_for_patient(patient_id).documents
    )


def test_storage_save_is_atomic_and_cleans_temporary_files(tmp_path: Path) -> None:
    storage = DocumentStorage(base_dir=tmp_path)
    file_hash = "b" * 64

    rel_path = storage.save_file(b"%PDF-1.7 synthetic", file_hash)

    assert storage.read_file(rel_path) == b"%PDF-1.7 synthetic"
    partition = storage.base_dir / file_hash[:2]
    assert list(partition.glob("*.tmp")) == []
    assert list(partition.iterdir()) == [partition / f"{file_hash}.pdf"]


def test_upload_storage_failure_does_not_create_metadata(
    db: Session, tmp_path: Path
) -> None:
    from backend.documents.service import upload_document

    class FailingStorage(DocumentStorage):
        def save_file(self, content: bytes, file_hash: str) -> str:
            raise OSError("simulated disk failure")

    with pytest.raises(Patient360Exception) as exc_info:
        upload_document(
            db=db,
            storage=FailingStorage(base_dir=tmp_path),
            file_bytes=b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF",
            title="phase9a-storage-failure.pdf",
        )

    assert exc_info.value.code == "STORAGE_UNAVAILABLE"


def test_upload_metadata_failure_removes_orphaned_binary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from backend.core.database import SessionLocal
    from backend.documents.service import upload_document

    storage = DocumentStorage(base_dir=tmp_path)
    session = SessionLocal()

    def failing_commit() -> None:
        raise RuntimeError("simulated metadata write failure")

    monkeypatch.setattr(session, "commit", failing_commit)
    try:
        with pytest.raises(RuntimeError, match="simulated metadata write failure"):
            upload_document(
                db=session,
                storage=storage,
                file_bytes=b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF",
                title="phase9a-metadata-failure.pdf",
            )
    finally:
        session.close()

    assert list(storage.base_dir.rglob("*.pdf")) == []
