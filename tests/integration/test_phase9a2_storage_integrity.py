"""Phase 9A.2 regression tests for cross-patient document binary integrity.

The storage layer is content-addressed, so documents that share identical bytes (even for
different patients) share one physical PDF. These tests pin the invariant that a binary is only
reclaimed when no active document still references it.
"""

import os
import threading
import uuid
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.auth.service import get_user_by_email
from backend.core.database import SessionLocal
from backend.documents.service import (
    delete_binary_if_unreferenced,
    delete_document,
    upload_document,
)
from backend.documents.storage import DocumentStorage
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.patient import Patient

LIVE_INFRA_ENABLED = os.environ.get("RUN_LIVE_INFRA_TESTS") == "1"


@pytest.fixture(autouse=True)
def _isolate_derived_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep these storage tests offline; derived vector/BM25 cleanup has its own coverage."""

    class _NoopStore:
        def delete_document_chunks(self, document_id: str) -> None:
            return None

    class _NoopBm25:
        def delete_document_chunks(self, patient_id: str, document_id: str) -> None:
            return None

    monkeypatch.setattr("backend.vector.weaviate_store.get_weaviate_vector_store", lambda: _NoopStore())
    monkeypatch.setattr("backend.retrieval.bm25.get_bm25_registry", lambda: _NoopBm25())


def _admin(db: Session):
    admin = get_user_by_email(db, "admin@patient360.org")
    assert admin is not None
    return admin


def _make_patient(db: Session, label: str) -> Patient:
    patient = Patient(
        mrn_synthetic=f"SYN-P9A2-{label}-{uuid.uuid4().hex[:8]}",
        first_name="Phase",
        last_name="NineA2",
        date_of_birth=date(1980, 1, 1),
        gender="Other",
        primary_condition="Synthetic storage integrity",
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient


def _pdf_bytes(marker: str) -> bytes:
    return (
        f"%PDF-1.4\n% Phase 9A.2 synthetic {marker} {uuid.uuid4().hex}\n"
        "1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    ).encode()


def _teardown(db: Session, doc_ids: list[str], patient_ids: list[str]) -> None:
    db.rollback()
    if doc_ids:
        db.query(DocumentChunk).filter(DocumentChunk.document_id.in_(doc_ids)).delete(
            synchronize_session=False
        )
        db.query(Document).filter(Document.id.in_(doc_ids)).delete(synchronize_session=False)
    if patient_ids:
        db.query(Patient).filter(Patient.id.in_(patient_ids)).delete(synchronize_session=False)
    db.commit()


def _create_patient_api(client: TestClient, headers: dict[str, str], label: str) -> str:
    response = client.post(
        "/api/v1/patients",
        headers=headers,
        json={
            "mrn_synthetic": f"SYN-P9A2-API-{label}-{uuid.uuid4().hex[:8]}",
            "first_name": "Phase",
            "last_name": "NineA2",
            "date_of_birth": "1981-02-02",
            "gender": "Other",
            "primary_condition": "Synthetic storage integrity",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


# ---------------------------------------------------------------------------
# Test A - cross-patient identical content
# ---------------------------------------------------------------------------


def test_cross_patient_identical_content_survives_other_patient_delete(
    db: Session, tmp_path: Path
) -> None:
    admin = _admin(db)
    storage = DocumentStorage(base_dir=tmp_path)
    patient_a = _make_patient(db, "A")
    patient_b = _make_patient(db, "B")
    doc_ids: list[str] = []
    try:
        shared = _pdf_bytes("cross-patient")
        doc_a, dup_a = upload_document(
            db, storage, shared, "patient-a.pdf", patient_id=patient_a.id, current_user=admin
        )
        doc_b, dup_b = upload_document(
            db, storage, shared, "patient-b.pdf", patient_id=patient_b.id, current_user=admin
        )
        doc_ids.extend([doc_a.id, doc_b.id])

        assert dup_a is False and dup_b is False
        assert doc_a.file_path == doc_b.file_path
        assert storage.exists(doc_a.file_path) is True

        assert delete_document(db, storage, doc_a.id, admin) is True

        db.expire_all()
        survivor = db.query(Document).filter(Document.id == doc_b.id).one()
        assert survivor.is_deleted is False
        assert storage.exists(survivor.file_path) is True
        assert storage.read_file(survivor.file_path) == shared
        assert (
            db.query(Document)
            .filter(Document.file_path == survivor.file_path, Document.is_deleted.is_(False))
            .count()
            == 1
        )
    finally:
        _teardown(db, doc_ids, [patient_a.id, patient_b.id])


def test_other_patient_can_download_after_shared_document_delete(
    client: TestClient,
    db: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reviewer_headers: dict[str, str],
) -> None:
    storage = DocumentStorage(base_dir=tmp_path)
    monkeypatch.setattr("backend.api.v1.documents.get_storage", lambda: storage)

    patient_a = _create_patient_api(client, reviewer_headers, "A")
    patient_b = _create_patient_api(client, reviewer_headers, "B")
    doc_ids: list[str] = []
    try:
        shared = _pdf_bytes("api-download")

        def upload(patient_id: str, name: str) -> str:
            response = client.post(
                "/api/v1/documents/upload",
                headers=reviewer_headers,
                data={"patient_id": patient_id, "title": name},
                files={"file": (name, shared, "application/pdf")},
            )
            assert response.status_code == 202, response.text
            return response.json()["document_id"]

        doc_a = upload(patient_a, "shared-a.pdf")
        doc_b = upload(patient_b, "shared-b.pdf")
        doc_ids.extend([doc_a, doc_b])

        doc_a_row = db.query(Document).filter(Document.id == doc_a).one()
        doc_b_row = db.query(Document).filter(Document.id == doc_b).one()
        assert doc_a_row.file_path == doc_b_row.file_path

        deleted = client.delete(f"/api/v1/documents/{doc_a}", headers=reviewer_headers)
        assert deleted.status_code == 200, deleted.text

        download = client.get(f"/api/v1/documents/{doc_b}/download", headers=reviewer_headers)
        assert download.status_code == 200, download.text
        assert download.content == shared
    finally:
        _teardown(db, doc_ids, [patient_a, patient_b])


# ---------------------------------------------------------------------------
# Test B - same-patient duplicates
# ---------------------------------------------------------------------------


def test_same_patient_duplicate_upload_is_idempotent_and_legacy_pair_is_safe(
    db: Session, tmp_path: Path
) -> None:
    admin = _admin(db)
    storage = DocumentStorage(base_dir=tmp_path)
    patient = _make_patient(db, "dup")
    doc_ids: list[str] = []
    try:
        data = _pdf_bytes("same-patient")
        doc, dup = upload_document(
            db, storage, data, "first.pdf", patient_id=patient.id, current_user=admin
        )
        doc_ids.append(doc.id)
        assert dup is False

        duplicate, is_dup = upload_document(
            db, storage, data, "second.pdf", patient_id=patient.id, current_user=admin
        )
        assert is_dup is True
        assert duplicate.id == doc.id
        assert doc.file_path == duplicate.file_path

        # Simulate a legacy/racy duplicate row that predates idempotent uploads.
        legacy = Document(
            patient_id=patient.id,
            title="legacy-duplicate.pdf",
            file_path=doc.file_path,
            file_hash_sha256=doc.file_hash_sha256,
            file_size_bytes=doc.file_size_bytes,
            mime_type="application/pdf",
        )
        db.add(legacy)
        db.commit()
        db.refresh(legacy)
        doc_ids.append(legacy.id)

        assert delete_document(db, storage, doc.id, admin) is True

        db.expire_all()
        survivor = db.query(Document).filter(Document.id == legacy.id).one()
        assert survivor.is_deleted is False
        assert storage.exists(survivor.file_path) is True
        assert storage.read_file(survivor.file_path) == data

        # The final active reference reclaims the shared binary.
        assert delete_document(db, storage, legacy.id, admin) is True
        assert storage.exists(legacy.file_path) is False
    finally:
        _teardown(db, doc_ids, [patient.id])


# ---------------------------------------------------------------------------
# Test C - last active reference
# ---------------------------------------------------------------------------


def test_last_active_reference_is_reclaimed(db: Session, tmp_path: Path) -> None:
    admin = _admin(db)
    storage = DocumentStorage(base_dir=tmp_path)
    patient = _make_patient(db, "single")
    doc_ids: list[str] = []
    try:
        data = _pdf_bytes("single-reference")
        doc, _ = upload_document(
            db, storage, data, "only.pdf", patient_id=patient.id, current_user=admin
        )
        doc_ids.append(doc.id)
        assert storage.exists(doc.file_path) is True

        assert delete_document(db, storage, doc.id, admin) is True

        assert storage.exists(doc.file_path) is False
        assert (
            db.query(Document)
            .filter(Document.file_path == doc.file_path, Document.is_deleted.is_(False))
            .count()
            == 0
        )
    finally:
        _teardown(db, doc_ids, [patient.id])


# ---------------------------------------------------------------------------
# Test D - soft-deleted documents are not active references
# ---------------------------------------------------------------------------


def test_soft_deleted_reference_does_not_keep_binary_alive(db: Session, tmp_path: Path) -> None:
    admin = _admin(db)
    storage = DocumentStorage(base_dir=tmp_path)
    patient_active = _make_patient(db, "active")
    patient_deleted = _make_patient(db, "removed")
    doc_ids: list[str] = []
    try:
        data = _pdf_bytes("soft-deleted")
        doc_active, _ = upload_document(
            db, storage, data, "active.pdf", patient_id=patient_active.id, current_user=admin
        )
        doc_removed, _ = upload_document(
            db, storage, data, "removed.pdf", patient_id=patient_deleted.id, current_user=admin
        )
        doc_ids.extend([doc_active.id, doc_removed.id])
        assert doc_active.file_path == doc_removed.file_path

        # Soft-delete the second row directly so it is not counted as an active reference, while
        # its file is deliberately left on disk.
        doc_removed.is_deleted = True
        db.commit()

        assert storage.exists(doc_active.file_path) is True
        assert delete_document(db, storage, doc_active.id, admin) is True
        assert storage.exists(doc_active.file_path) is False

        db.expire_all()
        assert db.query(Document).filter(Document.id == doc_removed.id).one().is_deleted is True
    finally:
        _teardown(db, doc_ids, [patient_active.id, patient_deleted.id])


# ---------------------------------------------------------------------------
# Test E - failure handling
# ---------------------------------------------------------------------------


class _UnlinkFailingStorage(DocumentStorage):
    def delete_file(self, relative_path: str) -> bool:
        raise OSError("simulated unlink failure")


def test_filesystem_unlink_failure_keeps_document_and_file_consistent(
    db: Session, tmp_path: Path
) -> None:
    admin = _admin(db)
    storage = _UnlinkFailingStorage(base_dir=tmp_path)
    patient = _make_patient(db, "unlink-fail")
    doc_ids: list[str] = []
    try:
        data = _pdf_bytes("unlink-failure")
        doc, _ = upload_document(
            db, storage, data, "failure.pdf", patient_id=patient.id, current_user=admin
        )
        doc_ids.append(doc.id)

        assert delete_document(db, storage, doc.id, admin) is True

        db.expire_all()
        stored = db.query(Document).filter(Document.id == doc.id).one()
        assert stored.is_deleted is True
        # The unlink failed, so the binary is still present rather than missing for a live row.
        assert storage.exists(doc.file_path) is True
        assert storage.read_file(doc.file_path) == data
    finally:
        _teardown(db, doc_ids, [patient.id])


def test_delete_commit_failure_leaves_document_and_binary_intact(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = _admin(db)
    storage = DocumentStorage(base_dir=tmp_path)
    patient = _make_patient(db, "commit-fail")
    doc_ids: list[str] = []
    try:
        data = _pdf_bytes("delete-commit-failure")
        doc, _ = upload_document(
            db, storage, data, "commit-failure.pdf", patient_id=patient.id, current_user=admin
        )
        doc_ids.append(doc.id)

        def failing_commit() -> None:
            raise RuntimeError("simulated commit failure")

        with monkeypatch.context() as patch:
            patch.setattr(db, "commit", failing_commit)
            with pytest.raises(RuntimeError, match="simulated commit failure"):
                delete_document(db, storage, doc.id, admin)

        db.rollback()
        db.expire_all()
        stored = db.query(Document).filter(Document.id == doc.id).one()
        assert stored.is_deleted is False
        assert storage.exists(doc.file_path) is True
        assert storage.read_file(doc.file_path) == data
    finally:
        _teardown(db, doc_ids, [patient.id])


def test_upload_metadata_failure_does_not_delete_another_patients_binary(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = _admin(db)
    storage = DocumentStorage(base_dir=tmp_path)
    patient_a = _make_patient(db, "existing")
    patient_b = _make_patient(db, "failing-upload")
    doc_ids: list[str] = []
    try:
        shared = _pdf_bytes("metadata-failure")
        doc_a, _ = upload_document(
            db, storage, shared, "existing.pdf", patient_id=patient_a.id, current_user=admin
        )
        doc_ids.append(doc_a.id)
        assert storage.exists(doc_a.file_path) is True

        def failing_commit() -> None:
            raise RuntimeError("simulated metadata write failure")

        with monkeypatch.context() as patch:
            patch.setattr(db, "commit", failing_commit)
            with pytest.raises(RuntimeError, match="simulated metadata write failure"):
                upload_document(
                    db,
                    storage,
                    shared,
                    "failing.pdf",
                    patient_id=patient_b.id,
                    current_user=admin,
                )

        db.rollback()
        assert storage.exists(doc_a.file_path) is True
        assert storage.read_file(doc_a.file_path) == shared
        assert db.query(Document).filter(Document.patient_id == patient_b.id).count() == 0
    finally:
        _teardown(db, doc_ids, [patient_a.id, patient_b.id])


# ---------------------------------------------------------------------------
# Test F - concurrency
# ---------------------------------------------------------------------------


def test_concurrent_deletes_of_shared_binary_are_safe(db: Session, tmp_path: Path) -> None:
    admin = _admin(db)
    storage = DocumentStorage(base_dir=tmp_path)
    patient_a = _make_patient(db, "concurrent-a")
    patient_b = _make_patient(db, "concurrent-b")
    doc_ids: list[str] = []
    try:
        shared = _pdf_bytes("concurrent-delete")
        doc_a, _ = upload_document(
            db, storage, shared, "concurrent-a.pdf", patient_id=patient_a.id, current_user=admin
        )
        doc_b, _ = upload_document(
            db, storage, shared, "concurrent-b.pdf", patient_id=patient_b.id, current_user=admin
        )
        doc_ids.extend([doc_a.id, doc_b.id])
        assert doc_a.file_path == doc_b.file_path

        barrier = threading.Barrier(2)
        errors: list[BaseException] = []

        def delete_in_thread(document_id: str) -> None:
            session = SessionLocal()
            try:
                user = get_user_by_email(session, "admin@patient360.org")
                assert user is not None
                barrier.wait(timeout=10)
                delete_document(session, storage, document_id, user)
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(exc)
            finally:
                session.close()

        threads = [
            threading.Thread(target=delete_in_thread, args=(doc_a.id,)),
            threading.Thread(target=delete_in_thread, args=(doc_b.id,)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
            assert not thread.is_alive()

        assert errors == []
        db.expire_all()
        assert (
            db.query(Document)
            .filter(Document.file_path == doc_a.file_path, Document.is_deleted.is_(False))
            .count()
            == 0
        )
        assert storage.exists(doc_a.file_path) is False
    finally:
        _teardown(db, doc_ids, [patient_a.id, patient_b.id])


def test_upload_and_delete_race_never_leaves_active_document_without_binary(
    db: Session, tmp_path: Path
) -> None:
    admin = _admin(db)
    patient_a = _make_patient(db, "race-upload")
    patient_b = _make_patient(db, "race-delete")
    doc_ids: list[str] = []
    try:
        shared = _pdf_bytes("upload-delete-race")
        doc_b, _ = upload_document(
            db, DocumentStorage(base_dir=tmp_path),
            shared, "race-delete.pdf", patient_id=patient_b.id, current_user=admin,
        )
        doc_ids.append(doc_b.id)

        save_started = threading.Event()
        resume_save = threading.Event()
        soft_deleted = threading.Event()
        errors: list[BaseException] = []
        uploaded_ids: list[str] = []

        class PausingStorage(DocumentStorage):
            def save_file(self, content: bytes, file_hash: str) -> str:
                result = super().save_file(content, file_hash)
                save_started.set()
                if not resume_save.wait(timeout=10):
                    raise TimeoutError("upload test was not resumed")
                return result

        storage = PausingStorage(base_dir=tmp_path)

        def upload_thread() -> None:
            session = SessionLocal()
            try:
                user = get_user_by_email(session, "admin@patient360.org")
                assert user is not None
                doc, _ = upload_document(
                    session, storage, shared, "race-upload.pdf",
                    patient_id=patient_a.id, current_user=user,
                )
                uploaded_ids.append(doc.id)
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(exc)
            finally:
                session.close()

        def delete_thread() -> None:
            session = SessionLocal()
            try:
                user = get_user_by_email(session, "admin@patient360.org")
                assert user is not None
                original_commit = session.commit

                def commit_and_signal() -> None:
                    original_commit()
                    soft_deleted.set()

                session.commit = commit_and_signal  # type: ignore[method-assign]
                delete_document(session, storage, doc_b.id, user)
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(exc)
            finally:
                session.close()

        uploader = threading.Thread(target=upload_thread)
        uploader.start()
        assert save_started.wait(timeout=10), "upload never reached save_file"

        deleter = threading.Thread(target=delete_thread)
        deleter.start()
        assert soft_deleted.wait(timeout=10), "delete never committed its soft-delete"

        resume_save.set()
        uploader.join(timeout=15)
        deleter.join(timeout=15)
        assert not uploader.is_alive() and not deleter.is_alive()
        assert errors == []

        assert len(uploaded_ids) == 1
        doc_ids.append(uploaded_ids[0])
        db.expire_all()
        survivor = db.query(Document).filter(Document.id == uploaded_ids[0]).one()
        deleted = db.query(Document).filter(Document.id == doc_b.id).one()
        assert survivor.is_deleted is False
        assert deleted.is_deleted is True
        assert storage.exists(survivor.file_path) is True
        assert storage.read_file(survivor.file_path) == shared
    finally:
        _teardown(db, doc_ids, [patient_a.id, patient_b.id])


# ---------------------------------------------------------------------------
# Test F (live) - PostgreSQL advisory lock path across independent sessions
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not LIVE_INFRA_ENABLED, reason="Live infrastructure tests require RUN_LIVE_INFRA_TESTS=1"
)
def test_live_postgres_reference_aware_reclamation(tmp_path: Path) -> None:
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from backend.core.config import Settings

    live_settings = Settings(_env_file=".env")
    engine = create_engine(str(live_settings.DATABASE_URL), pool_pre_ping=True)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    storage = DocumentStorage(base_dir=tmp_path)
    data = _pdf_bytes("live-postgres")
    from backend.documents.validator import calculate_sha256

    file_hash = calculate_sha256(data)
    rel_path = storage.save_file(data, file_hash)

    sessions = [session_factory() for _ in range(4)]
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar() == 1

        first, second = sessions[0], sessions[1]
        doc_a = Document(
            patient_id=None,
            title="phase9a2-live-a.pdf",
            file_path=rel_path,
            file_hash_sha256=file_hash,
            file_size_bytes=len(data),
            mime_type="application/pdf",
        )
        doc_b = Document(
            patient_id=None,
            title="phase9a2-live-b.pdf",
            file_path=rel_path,
            file_hash_sha256=file_hash,
            file_size_bytes=len(data),
            mime_type="application/pdf",
        )
        first.add_all([doc_a, doc_b])
        first.commit()

        # One active reference keeps the shared binary.
        first.query(Document).filter(Document.id == doc_a.id).one().is_deleted = True
        first.commit()
        assert delete_binary_if_unreferenced(first, storage, rel_path, file_hash) is False
        assert storage.exists(rel_path) is True

        # Remove the last active reference, then reclaim concurrently from two sessions.
        second.query(Document).filter(Document.id == doc_b.id).one().is_deleted = True
        second.commit()

        errors: list[BaseException] = []

        def reclaim(session: Session) -> None:
            try:
                delete_binary_if_unreferenced(session, storage, rel_path, file_hash)
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(exc)

        threads = [
            threading.Thread(target=reclaim, args=(sessions[2],)),
            threading.Thread(target=reclaim, args=(sessions[3],)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
            assert not thread.is_alive()

        assert errors == []
        assert storage.exists(rel_path) is False
    finally:
        for session in sessions:
            try:
                session.rollback()
                session.query(Document).filter(Document.file_path == rel_path).delete(
                    synchronize_session=False
                )
                session.commit()
            except Exception:
                session.rollback()
            finally:
                session.close()
        engine.dispose()
