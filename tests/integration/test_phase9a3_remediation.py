"""Phase 9A.3 regression tests: authentication/session, retrieval revalidation, upload limits,
trusted-proxy handling, and durable ingestion job leases."""

import io
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from backend.auth.revocation import _record_revocation
from backend.auth.service import get_user_by_email
from backend.core.config import settings
from backend.core.database import SessionLocal
from backend.core.exceptions import Patient360Exception
from backend.core.rate_limit import rate_limiter
from backend.core.security import create_access_token, create_refresh_token
from backend.documents.storage import get_storage
from backend.jobs import service as job_service
from backend.jobs.service import (
    enqueue_ingestion_job,
    recover_stale_jobs,
    renew_job_lease,
    retry_ingestion_job,
)
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.job import IngestionJob
from backend.models.patient import Patient, UserPatientPermission
from backend.models.user import User
from backend.rag.llm import LLMResponse
from backend.rag.service import RAGService
from backend.retrieval.bm25 import BM25SearchResult
from backend.retrieval.service import HybridRetrievalService
from backend.vector.store import VectorSearchResult


@pytest.fixture(autouse=True)
def isolated_rate_limiter(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Run each Phase 9A.3 test with a clean limiter and the limiter enabled."""
    rate_limiter.reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    yield
    rate_limiter.reset()


def _login(client: TestClient, email: str = "reviewer@patient360.org") -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Patient360Secure!"},
    )
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Priority A: authentication and session revocation
# ---------------------------------------------------------------------------


def test_decode_token_does_not_echo_decoder_internals() -> None:
    """A tampered token must yield a generic error rather than the underlying PyJWT message."""
    token = create_access_token(subject="user-a", role="reviewer")
    tampered = token[:-6] + "AAAAAA"
    with pytest.raises(Patient360Exception) as exc:
        from backend.core.security import decode_token

        decode_token(tampered, expected_type="access")
    assert exc.value.status_code == 401
    assert "signature" not in str(exc.value).lower()
    assert "invalid authentication token" in str(exc.value).lower()


def test_metrics_rejects_refresh_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """The metrics endpoint must only accept access tokens, not refresh tokens."""

    class _ProductionSettings:
        is_production = True
        METRICS_AUTH_TOKEN = ""

    monkeypatch.setattr("backend.main.settings", _ProductionSettings())

    from fastapi import HTTPException

    from backend.main import get_prometheus_metrics

    refresh = create_refresh_token(subject="metrics-user", role="admin")
    with pytest.raises(HTTPException) as exc:
        get_prometheus_metrics(authorization=f"Bearer {refresh}", x_metrics_token=None)
    assert exc.value.status_code == 401

    access = create_access_token(subject="metrics-user", role="admin")
    response = get_prometheus_metrics(authorization=f"Bearer {access}", x_metrics_token=None)
    assert response.status_code == 200


def test_logout_revokes_shared_session_without_sending_refresh_token(
    client: TestClient,
) -> None:
    """Logging out with only the access token must still invalidate the sibling refresh token."""
    tokens = _login(client)
    access = tokens["access_token"]
    refresh = tokens["refresh_token"]

    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access}"},
        json={},
    )
    assert logout.status_code == 200, logout.text

    # The refresh token's own jti was never submitted, but it shares the revoked session id.
    rejected = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert rejected.status_code == 401


def test_refresh_minted_before_logout_is_rejected_after_logout(client: TestClient) -> None:
    """A refresh racing a logout cannot leave a usable access token behind."""
    tokens = _login(client)
    original_access = tokens["access_token"]
    refresh = tokens["refresh_token"]

    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert refreshed.status_code == 200, refreshed.text
    raced_access = refreshed.json()["access_token"]

    # The raced access token is valid before logout.
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {raced_access}"}).status_code
        == 200
    )

    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {original_access}"},
        json={},
    )
    assert logout.status_code == 200, logout.text

    # The newly minted access token shares the revoked session and must be rejected.
    after = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {raced_access}"})
    assert after.status_code == 401
    assert after.json()["error"]["code"] == "UNAUTHORIZED"


def test_revocation_persistence_failure_raises_controlled_503() -> None:
    """A database failure while writing revocation must surface as a controlled error."""
    db = MagicMock()
    db.commit.side_effect = OperationalError("INSERT INTO token_revocations", {}, Exception("down"))

    with pytest.raises(Patient360Exception) as exc:
        _record_revocation(
            db,
            jti=str(uuid.uuid4()),
            subject="subject-1",
            token_type="access",
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )

    assert exc.value.status_code == 503
    assert exc.value.code == "REVOCATION_UNAVAILABLE"
    db.rollback.assert_called_once()


def test_logout_route_does_not_report_success_when_revocation_fails(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Logout must not return LOGGED_OUT if the revocation write could not be persisted."""
    tokens = _login(client)

    def _fail(*_args: object, **_kwargs: object) -> bool:
        raise Patient360Exception(
            message="Session revocation could not be recorded.",
            code="REVOCATION_UNAVAILABLE",
            status_code=503,
        )

    monkeypatch.setattr("backend.api.v1.auth.revoke_token_payload", _fail)

    response = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
        json={},
    )
    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "REVOCATION_UNAVAILABLE"
    assert "LOGGED_OUT" not in response.text


def _make_pdf_bytes(text: str) -> bytes:
    """Builds a small synthetic PDF used by upload/download tests."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 72), text, fontsize=11)
    buffer = io.BytesIO()
    doc.save(buffer)
    doc.close()
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Priority B: SQL revalidation of retrieved chunks
# ---------------------------------------------------------------------------


class _FakeVectorStore:
    def __init__(self, results: list[VectorSearchResult]) -> None:
        self._results = results

    def search(self, **_kwargs: object) -> list[VectorSearchResult]:
        return list(self._results)


class _FakeBM25Index:
    total_docs = 1

    def __init__(self, results: list[BM25SearchResult]) -> None:
        self._results = results

    def search(self, **_kwargs: object) -> list[BM25SearchResult]:
        return list(self._results)


class _FakeBM25Registry:
    def __init__(self, index: _FakeBM25Index) -> None:
        self._index = index

    def get_index_for_patient(self, _patient_id: str) -> _FakeBM25Index:
        return self._index


class _FakeReranker:
    enabled = False


class _FakeLLM:
    provider_name = "mock"

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.last_prompt = ""

    def generate_answer(
        self, prompt: str, system_prompt: str, temperature: float = 0.0
    ) -> LLMResponse:
        self.last_prompt = prompt
        return LLMResponse(
            content=self.answer,
            model="fake",
            prompt_tokens=0,
            completion_tokens=0,
            latency_ms=1,
            provider="mock",
        )


def _seed_patient(db: Session, label: str) -> Patient:
    patient = Patient(
        mrn_synthetic=f"SYN-9A3-{label}-{uuid.uuid4().hex[:8]}",
        first_name="Retrieval",
        last_name="Fixture",
        date_of_birth=date(1980, 1, 1),
        gender="other",
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient


def _seed_chunk(
    db: Session,
    patient_id: str,
    *,
    text: str,
    is_deleted: bool = False,
) -> tuple[Document, DocumentChunk]:
    document = Document(
        patient_id=patient_id,
        title=f"revalidation-{uuid.uuid4().hex[:8]}.pdf",
        file_path=f"{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.pdf",
        file_hash_sha256=uuid.uuid4().hex * 2,
        file_size_bytes=64,
        mime_type="application/pdf",
        doc_type="patient_record",
        is_deleted=is_deleted,
    )
    db.add(document)
    db.flush()
    chunk = DocumentChunk(
        document_id=document.id,
        chunk_index=0,
        page_number=1,
        content=text,
        raw_content=text,
        token_count=5,
        metadata_json={},
    )
    db.add(chunk)
    db.commit()
    db.refresh(document)
    db.refresh(chunk)
    return document, chunk


def _dense_result(
    document: Document,
    chunk: DocumentChunk,
    patient_id: str,
    score: float = 0.9,
) -> VectorSearchResult:
    return VectorSearchResult(
        chunk_id=chunk.id,
        document_id=document.id,
        patient_id=patient_id,
        page_number=chunk.page_number,
        chunk_index=chunk.chunk_index,
        content=chunk.content,
        raw_content=chunk.raw_content,
        score=score,
        doc_title=document.title,
        doc_type=document.doc_type,
        doc_date=None,
    )


def _sparse_result(
    document: Document,
    chunk: DocumentChunk,
    patient_id: str,
    score: float = 5.0,
) -> BM25SearchResult:
    return BM25SearchResult(
        chunk_id=chunk.id,
        document_id=document.id,
        patient_id=patient_id,
        page_number=chunk.page_number,
        chunk_index=chunk.chunk_index,
        content=chunk.content,
        raw_content=chunk.raw_content,
        score=score,
        doc_title=document.title,
        doc_type=document.doc_type,
        doc_date=None,
    )


def _retrieval_with(
    dense: list[VectorSearchResult],
    sparse: list[BM25SearchResult],
) -> HybridRetrievalService:
    return HybridRetrievalService(
        vector_store=_FakeVectorStore(dense),  # type: ignore[arg-type]
        bm25_registry=_FakeBM25Registry(_FakeBM25Index(sparse)),  # type: ignore[arg-type]
        reranker=_FakeReranker(),  # type: ignore[arg-type]
    )


def test_hybrid_retrieval_drops_deleted_stale_and_cross_patient_chunks(db: Session) -> None:
    """Merged candidates are revalidated against live, patient-owned SQL chunks."""
    patient = _seed_patient(db, "live")
    other_patient = _seed_patient(db, "other")

    live_doc, live_chunk = _seed_chunk(db, patient.id, text="LIVE metformin therapy")
    deleted_doc, deleted_chunk = _seed_chunk(
        db, patient.id, text="DELETED_SECRET discontinued therapy", is_deleted=True
    )
    other_doc, other_chunk = _seed_chunk(db, other_patient.id, text="OTHER patient secret")
    stale = VectorSearchResult(
        chunk_id=str(uuid.uuid4()),
        document_id=live_doc.id,
        patient_id=patient.id,
        page_number=1,
        chunk_index=0,
        content="STALE pointer content",
        raw_content="STALE pointer content",
        score=0.5,
        doc_title="stale.pdf",
        doc_type="patient_record",
        doc_date=None,
    )

    service = _retrieval_with(
        dense=[
            _dense_result(deleted_doc, deleted_chunk, patient.id, 0.99),
            _dense_result(live_doc, live_chunk, patient.id, 0.80),
            _dense_result(other_doc, other_chunk, patient.id, 0.70),
            stale,
        ],
        sparse=[
            _sparse_result(live_doc, live_chunk, patient.id, 9.0),
            _sparse_result(deleted_doc, deleted_chunk, patient.id, 8.0),
        ],
    )

    results, _meta = service.search("metformin", patient.id, top_k=5, db=db)

    assert [result.chunk_id for result in results] == [live_chunk.id]


def test_hybrid_retrieval_fails_closed_when_sql_revalidation_errors(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A SQL failure must drop all candidates rather than return unverified evidence."""
    patient = _seed_patient(db, "sql-failure")
    document, chunk = _seed_chunk(db, patient.id, text="Valid but unverifiable")
    service = _retrieval_with(
        dense=[_dense_result(document, chunk, patient.id)],
        sparse=[],
    )

    def _raise(*_args: object, **_kwargs: object) -> None:
        raise OperationalError("SELECT document_chunks", {}, Exception("connection lost"))

    monkeypatch.setattr(db, "query", _raise)

    results, _meta = service.search("valid", patient.id, top_k=5, db=db)
    assert results == []


def test_rag_prompt_and_citations_exclude_soft_deleted_chunk(db: Session) -> None:
    """Deleted chunk text never reaches the prompt, and cannot be a supported citation."""
    patient = _seed_patient(db, "rag")
    live_doc, live_chunk = _seed_chunk(db, patient.id, text="LIVE metformin 500 mg daily")
    deleted_doc, deleted_chunk = _seed_chunk(
        db, patient.id, text="DELETED_SECRET warfarin 20 mg", is_deleted=True
    )

    retrieval = _retrieval_with(
        dense=[
            _dense_result(deleted_doc, deleted_chunk, patient.id, 0.99),
            _dense_result(live_doc, live_chunk, patient.id, 0.70),
        ],
        sparse=[],
    )
    fake_llm = _FakeLLM(
        answer=(
            f"Warfarin dose was 20 mg [Doc: {deleted_doc.id}, Page: 1]. "
            f"Metformin is 500 mg daily [Doc: {live_doc.id}, Page: 1]."
        )
    )
    rag = RAGService(retrieval_service=retrieval, llm_provider=fake_llm)  # type: ignore[arg-type]

    response = rag.query("What medications is the patient taking?", patient.id, top_k=5, db=db)

    assert "DELETED_SECRET" not in fake_llm.last_prompt
    deleted_citations = [c for c in response.citations if c.document_id == deleted_doc.id]
    assert deleted_citations
    assert all(c.verification_status != "supported" for c in deleted_citations)
    assert all("DELETED_SECRET" not in c.exact_quote for c in deleted_citations)

    live_citations = [c for c in response.citations if c.document_id == live_doc.id]
    assert live_citations
    assert any(c.verification_status in {"supported", "partially_supported"} for c in live_citations)


# ---------------------------------------------------------------------------
# Priority D: bounded uploads and safe download headers
# ---------------------------------------------------------------------------


def _create_patient_api(client: TestClient, headers: dict[str, str], label: str) -> str:
    response = client.post(
        "/api/v1/patients",
        headers=headers,
        json={
            "mrn_synthetic": f"SYN-9A3-{label}-{uuid.uuid4().hex[:8]}",
            "first_name": "Upload",
            "last_name": "Fixture",
            "date_of_birth": "1980-01-01",
            "gender": "Other",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _upload_pdf(
    client: TestClient,
    headers: dict[str, str],
    patient_id: str,
    title: str,
    content: bytes,
) -> object:
    return client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"patient_id": patient_id, "title": title, "doc_type": "patient_record"},
        files={"file": (f"{uuid.uuid4().hex[:8]}.pdf", io.BytesIO(content), "application/pdf")},
    )


class _ChunkedUpload:
    """Minimal UploadFile stand-in yielding attacker-controlled chunks."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)

    async def read(self, _size: int = -1) -> bytes:
        return self._chunks.pop(0) if self._chunks else b""

    async def close(self) -> None:
        return None


async def test_bounded_upload_read_rejects_by_actual_bytes_not_declared_length() -> None:
    """The byte limit is enforced from the stream, independent of Content-Length."""
    from backend.api.v1.documents import _read_upload_bounded

    upload = _ChunkedUpload([b"%PDF-1.4\n", b"A" * 8, b"B" * 8])
    with pytest.raises(Patient360Exception) as exc:
        await _read_upload_bounded(upload, max_bytes=10)  # type: ignore[arg-type]

    assert exc.value.status_code == 413
    assert exc.value.code == "FILE_TOO_LARGE"


def test_oversized_upload_is_rejected_without_persisting_document(
    client: TestClient,
    reviewer_headers: dict[str, str],
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An oversized stream returns 413 and leaves no document row behind."""
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)
    patient_id = _create_patient_api(client, reviewer_headers, "oversize")
    oversized = b"%PDF-1.4\n" + b"A" * (1024 * 1024 + 2048)

    response = _upload_pdf(client, reviewer_headers, patient_id, "oversized.pdf", oversized)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"
    persisted = db.query(Document).filter(Document.patient_id == patient_id).count()
    assert persisted == 0


def test_download_content_disposition_escapes_user_controlled_title(
    client: TestClient,
    reviewer_headers: dict[str, str],
) -> None:
    """A crafted document title cannot break out of the Content-Disposition header."""
    patient_id = _create_patient_api(client, reviewer_headers, "header")
    title = 'evil"\r\nX-Injected: 1/../报告.pdf'
    pdf_content = _make_pdf_bytes("HEADER SAFETY")
    upload = _upload_pdf(client, reviewer_headers, patient_id, title, pdf_content)
    assert upload.status_code == 202, upload.text

    download = client.get(
        f"/api/v1/documents/{upload.json()['document_id']}/download",
        headers=reviewer_headers,
    )
    assert download.status_code == 200, download.text

    disposition = download.headers["content-disposition"]
    assert "\r" not in disposition
    assert "\n" not in disposition
    assert "filename*=UTF-8''" in disposition
    assert "%E6%8A%A5%E5%91%8A" in disposition
    assert disposition.count('filename="') == 1
    assert "x-injected" not in download.headers
    assert download.content == pdf_content


# ---------------------------------------------------------------------------
# Priority E: durable job claims, leases, heartbeats, and write authorization
# ---------------------------------------------------------------------------


def _utc(value: datetime | None) -> datetime | None:
    """Normalizes naive SQLite datetime values for Python comparisons."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _seed_standalone_document(
    db: Session,
    label: str,
    *,
    ingestion_status: str = "pending",
) -> Document:
    """Seeds a document with no patient so permission checks are bypassed."""
    document = Document(
        title=f"job-fixture-{label}-{uuid.uuid4().hex[:8]}.pdf",
        file_path=f"{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.pdf",
        file_hash_sha256=uuid.uuid4().hex * 2,
        file_size_bytes=64,
        mime_type="application/pdf",
        doc_type="patient_record",
        ingestion_status=ingestion_status,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def _lookup_user_id(email: str) -> str:
    with SessionLocal() as session:
        user = session.query(User).filter(User.email == email.lower()).first()
        assert user is not None, f"Missing seeded user {email}"
        return user.id


def test_only_one_active_job_per_document_is_enforced_by_database(db: Session) -> None:
    """The unique active_document_id constraint blocks a second active job for a document."""
    document = _seed_standalone_document(db, "unique")
    db.add(
        IngestionJob(
            document_id=document.id,
            status="queued",
            attempts=0,
            max_attempts=3,
            active_document_id=document.id,
        )
    )
    db.commit()

    db.add(
        IngestionJob(
            document_id=document.id,
            status="queued",
            attempts=0,
            max_attempts=3,
            active_document_id=document.id,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_enqueue_returns_existing_active_job_without_dispatch(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enqueueing while a job is active returns the existing job and never double-dispatches."""
    document = _seed_standalone_document(db, "dup")
    db.add(
        IngestionJob(
            document_id=document.id,
            status="queued",
            attempts=0,
            max_attempts=3,
            active_document_id=document.id,
        )
    )
    db.commit()

    # Unlinked system documents are administratively scoped (Phase 9C), so use the admin actor.
    user = get_user_by_email(db, "admin@patient360.org")
    assert user is not None
    submitted: list[object] = []
    monkeypatch.setattr(job_service._job_executor, "submit", lambda *a, **k: submitted.append(a))

    first = enqueue_ingestion_job(db, get_storage(), document.id, user)
    second = enqueue_ingestion_job(db, get_storage(), document.id, user)

    assert first.id == second.id
    assert submitted == []


def test_two_workers_cannot_process_the_same_job_twice(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A duplicate worker invocation must not run the ingestion pipeline again."""
    user_id = _lookup_user_id("reviewer@patient360.org")
    document_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    document = Document(
        id=document_id,
        title=f"job-two-workers-{uuid.uuid4().hex[:8]}.pdf",
        file_path=f"{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.pdf",
        file_hash_sha256=uuid.uuid4().hex * 2,
        file_size_bytes=64,
        mime_type="application/pdf",
        doc_type="patient_record",
    )
    job = IngestionJob(
        id=job_id,
        document_id=document_id,
        status="queued",
        attempts=0,
        max_attempts=3,
        active_document_id=document_id,
    )
    db.add(document)
    db.add(job)
    db.commit()

    calls: list[str] = []

    def fake_ingest(**kwargs: object) -> None:
        calls.append(str(kwargs["document_id"]))

    monkeypatch.setattr(job_service, "ingest_document", fake_ingest)
    job_service._execute_background_job(job_id, document_id, user_id)
    job_service._execute_background_job(job_id, document_id, user_id)

    assert len(calls) == 1
    stored = db.query(IngestionJob).filter(IngestionJob.id == job_id).first()
    assert stored is not None
    assert stored.status == "completed"
    assert stored.attempts == 1


def test_expired_lease_is_recovered_while_live_lease_is_preserved(db: Session) -> None:
    """Only the job whose lease expired is failed; a live lease is left untouched."""
    expired_doc = _seed_standalone_document(db, "lease-expired", ingestion_status="processing")
    live_doc = _seed_standalone_document(db, "lease-live", ingestion_status="processing")
    now = datetime.now(UTC)
    expired_job = IngestionJob(
        document_id=expired_doc.id,
        status="processing",
        attempts=1,
        max_attempts=3,
        active_document_id=expired_doc.id,
        lease_owner="dead-worker",
        lease_expires_at=now - timedelta(seconds=5),
    )
    live_job = IngestionJob(
        document_id=live_doc.id,
        status="processing",
        attempts=1,
        max_attempts=3,
        active_document_id=live_doc.id,
        lease_owner="live-worker",
        lease_expires_at=now + timedelta(seconds=300),
    )
    db.add(expired_job)
    db.add(live_job)
    db.commit()

    assert recover_stale_jobs(db, document_id=expired_doc.id) == 1

    db.refresh(expired_job)
    db.refresh(live_job)
    assert expired_job.status == "failed"
    assert expired_job.lease_owner is None
    assert expired_job.active_document_id is None
    assert live_job.status == "processing"
    assert live_job.lease_owner == "live-worker"
    db.refresh(expired_doc)
    assert expired_doc.ingestion_status == "failed"
    db.refresh(live_doc)
    assert live_doc.ingestion_status == "processing"


def test_renew_job_lease_is_owner_scoped(db: Session) -> None:
    """A lease can only be renewed by the recorded owner; other owners are rejected."""
    document = _seed_standalone_document(db, "renew")
    job = IngestionJob(
        document_id=document.id,
        status="processing",
        attempts=1,
        max_attempts=3,
        active_document_id=document.id,
        lease_owner="owner-a",
        lease_expires_at=datetime.now(UTC),
    )
    db.add(job)
    db.commit()

    assert renew_job_lease(db, job.id, "owner-b") is False
    assert renew_job_lease(db, job.id, "owner-a") is True

    db.refresh(job)
    expires_at = _utc(job.lease_expires_at)
    assert expires_at is not None
    assert expires_at > datetime.now(UTC)


def test_active_job_heartbeat_renews_lease(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The heartbeat thread repeatedly renews the lease for its owner."""
    document = _seed_standalone_document(db, "hb")
    job = IngestionJob(
        document_id=document.id,
        status="processing",
        attempts=1,
        max_attempts=3,
        active_document_id=document.id,
        lease_owner="owner-a",
        lease_expires_at=datetime.now(UTC) + timedelta(seconds=300),
    )
    db.add(job)
    db.commit()

    monkeypatch.setattr(settings, "INGESTION_JOB_HEARTBEAT_SECONDS", 1)
    calls: list[str] = []

    def fake_renew(_session: Session, job_id: str, owner: str) -> bool:
        calls.append(owner)
        return True

    monkeypatch.setattr(job_service, "renew_job_lease", fake_renew)
    stop, thread = job_service._start_heartbeat(job.id, "owner-a")
    try:
        deadline = time.monotonic() + 5
        while not calls and time.monotonic() < deadline:
            time.sleep(0.05)
        assert calls == ["owner-a"]
    finally:
        stop.set()
        thread.join(timeout=5)
        assert not thread.is_alive()


def test_crashed_worker_job_is_recoverable_after_lease_expiry(db: Session) -> None:
    """A crashed worker's job is failed once its lease expires, and its document fails too."""
    document = _seed_standalone_document(db, "crash", ingestion_status="processing")
    now = datetime.now(UTC)
    job = IngestionJob(
        document_id=document.id,
        status="processing",
        attempts=1,
        max_attempts=3,
        active_document_id=document.id,
        lease_owner="crashed-worker",
        lease_expires_at=now - timedelta(seconds=5),
    )
    db.add(job)
    db.commit()

    assert recover_stale_jobs(db, document_id=document.id) == 1

    db.refresh(job)
    assert job.status == "failed"
    assert job.lease_owner is None
    assert job.active_document_id is None
    db.refresh(document)
    assert document.ingestion_status == "failed"


def test_missing_user_marks_job_dead_letter(db: Session) -> None:
    """A queued job whose requesting user no longer exists is dead-lettered."""
    document = _seed_standalone_document(db, "missing-user")
    job = IngestionJob(
        document_id=document.id,
        status="queued",
        attempts=0,
        max_attempts=3,
    )
    db.add(job)
    db.commit()

    job_service._execute_background_job(job.id, document.id, str(uuid.uuid4()))

    db.refresh(job)
    assert job.status == "dead_letter"
    assert job.error_message is not None
    assert "no longer exists" in job.error_message


def test_retry_transitions_atomically_and_is_idempotent(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed job can be retried once; a concurrent retry of the same job is a no-op."""
    document = _seed_standalone_document(db, "retry")
    job = IngestionJob(
        document_id=document.id,
        status="failed",
        attempts=3,
        max_attempts=3,
    )
    db.add(job)
    db.commit()

    # Unlinked system documents are administratively scoped (Phase 9C), so use the admin actor.
    user = get_user_by_email(db, "admin@patient360.org")
    assert user is not None
    monkeypatch.setattr(job_service._job_executor, "submit", lambda *a, **k: None)

    first = retry_ingestion_job(db, get_storage(), job.id, user)
    assert first.status == "queued"
    assert first.attempts == 0

    second = retry_ingestion_job(db, get_storage(), job.id, user)
    assert second.id == first.id
    assert second.status == "queued"

    db.refresh(job)
    assert job.status == "queued"
    assert job.attempts == 0


def test_read_only_user_cannot_trigger_ingest_recover_or_async(
    client: TestClient,
    reviewer_headers: dict[str, str],
    researcher_headers: dict[str, str],
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A read-only user may not trigger ingestion, recovery, or async enqueue, but may read job status."""
    patient_id = _create_patient_api(client, reviewer_headers, "authz-e")
    pdf_content = _make_pdf_bytes("AUTHZ")
    upload = _upload_pdf(client, reviewer_headers, patient_id, "authz.pdf", pdf_content)
    assert upload.status_code == 202, upload.text
    doc_id = upload.json()["document_id"]

    # Without any permission the researcher cannot even read the document.
    ingest_resp = client.post(f"/api/v1/documents/{doc_id}/ingest", headers=researcher_headers)
    assert ingest_resp.status_code == 403

    researcher = get_user_by_email(db, "researcher@patient360.org")
    assert researcher is not None
    db.add(
        UserPatientPermission(
            user_id=researcher.id,
            patient_id=patient_id,
            permission_level="read",
        )
    )
    db.commit()

    # Read-only permission: document access is allowed, but ingestion triggers are rejected.
    ingest_resp = client.post(f"/api/v1/documents/{doc_id}/ingest", headers=researcher_headers)
    assert ingest_resp.status_code == 403
    recover_resp = client.post(f"/api/v1/documents/{doc_id}/recover", headers=researcher_headers)
    assert recover_resp.status_code == 403
    async_resp = client.post(f"/api/v1/documents/{doc_id}/ingest-async", headers=researcher_headers)
    assert async_resp.status_code == 403

    # A job status read is still allowed with read permission.
    monkeypatch.setattr(job_service._job_executor, "submit", lambda *a, **k: None)
    enqueue_resp = client.post(f"/api/v1/documents/{doc_id}/ingest-async", headers=reviewer_headers)
    assert enqueue_resp.status_code == 202, enqueue_resp.text
    job_id = enqueue_resp.json()["id"]
    status_resp = client.get(f"/api/v1/documents/jobs/{job_id}", headers=researcher_headers)
    assert status_resp.status_code == 200, status_resp.text


def test_content_disposition_preserves_normal_titles() -> None:
    """A normal document title keeps a quoted fallback and an RFC 5987 encoded value."""
    from backend.api.v1.documents import _content_disposition

    disposition = _content_disposition("Annual Report.pdf")
    assert 'filename="Annual Report.pdf"' in disposition
    assert "filename*=UTF-8''Annual%20Report.pdf" in disposition


def test_content_disposition_falls_back_for_empty_title() -> None:
    """An empty title cannot inject header content."""
    from backend.api.v1.documents import _content_disposition

    disposition = _content_disposition("")
    assert disposition.startswith('inline; filename="document.pdf"')
    assert "filename*=UTF-8''document.pdf" in disposition


async def test_bounded_upload_read_accepts_file_exactly_at_limit() -> None:
    """A stream whose actual size equals the maximum is accepted."""
    from backend.api.v1.documents import _read_upload_bounded

    upload = _ChunkedUpload([b"A" * 10])
    data = await _read_upload_bounded(upload, max_bytes=10)  # type: ignore[arg-type]
    assert data == b"A" * 10
