"""Document upload, metadata persistence, and access management service."""

import hashlib
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.audit.service import log_audit_event
from backend.core.exceptions import AuthorizationError, EntityNotFoundError, Patient360Exception
from backend.documents.storage import DocumentStorageBackend
from backend.documents.validator import validate_pdf_file
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.user import User
from backend.patients.service import check_user_patient_access, get_patient

logger = logging.getLogger(__name__)

# Content-addressed binaries are shared by every document with identical bytes, regardless of
# patient. Mutating (writing or reclaiming) one is therefore a critical section keyed by the
# content hash. PostgreSQL runs use a transaction-scoped advisory lock, which coordinates across
# processes and instances. Other dialects (SQLite, used for dev/test) fall back to fixed-size
# process-local lock stripes; those deployments are single-process and must not share a storage
# directory across processes.
_LOCAL_BINARY_LOCK_STRIPES = [threading.RLock() for _ in range(256)]

# Documents are authorized in one of three explicit scopes:
#   1. Patient-scoped (patient_id set): the caller needs patient read/write permission.
#   2. Shared research library (no patient, doc_type == "research_paper"): any authenticated
#      user may read the published literature, but only administrators may mutate it.
#   3. System-owned (no patient, any other doc_type): administrators only.
# A document must never be globally accessible merely because patient_id is NULL.
_PRIVILEGED_DOCUMENT_ROLES = ("admin", "hospital_admin")
_SHARED_LIBRARY_DOC_TYPE = "research_paper"


def is_privileged_document_user(user: User | None) -> bool:
    """Returns True for platform-wide administrative roles."""
    return user is not None and user.role in _PRIVILEGED_DOCUMENT_ROLES


def is_shared_library_document(document: Document) -> bool:
    """Returns True for non-patient research literature shared read-only with authenticated users."""
    return document.patient_id is None and document.doc_type == _SHARED_LIBRARY_DOC_TYPE


def ensure_document_read_access(db: Session, user: User | None, document: Document) -> None:
    """Enforces the read authorization scope of a document (see the scope model above)."""
    if document.patient_id:
        # Fail closed: a patient-linked document is never readable without an authenticated
        # user context, even if a future internal caller forgets to pass one.
        if user is None or not check_user_patient_access(
            db, user, document.patient_id, min_permission="read"
        ):
            raise AuthorizationError(
                f"User is not authorized to access documents for patient '{document.patient_id}'."
            )
        return

    if user is None:
        raise AuthorizationError("Authentication is required to access this document.")
    if is_privileged_document_user(user) or is_shared_library_document(document):
        return
    raise AuthorizationError(
        "This document is not associated with an authorized patient dossier."
    )


def ensure_document_write_access(db: Session, user: User | None, document: Document) -> None:
    """Enforces the mutation authorization scope of a document (see the scope model above)."""
    if document.patient_id:
        if user is None or not check_user_patient_access(
            db, user, document.patient_id, min_permission="write"
        ):
            raise AuthorizationError(
                f"User is not authorized to modify documents for patient '{document.patient_id}'."
            )
        return

    if not is_privileged_document_user(user):
        raise AuthorizationError(
            "Only administrators may modify documents that are not linked to a patient dossier."
        )


def _content_digest(file_hash: str) -> bytes:
    return hashlib.sha256(file_hash.encode("utf-8")).digest()


def _advisory_lock_id(file_hash: str) -> int:
    """Maps a content hash to a stable signed 64-bit PostgreSQL advisory-lock identifier."""
    return int.from_bytes(_content_digest(file_hash)[:8], "big", signed=True)


def _is_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _local_binary_lock(file_hash: str) -> threading.RLock:
    digest = _content_digest(file_hash)
    stripe = int.from_bytes(digest[:4], "big") % len(_LOCAL_BINARY_LOCK_STRIPES)
    return _LOCAL_BINARY_LOCK_STRIPES[stripe]


@contextmanager
def binary_write_lock(db: Session, file_hash: str) -> Iterator[None]:
    """Serializes a binary write with reference-aware deletion for the same content hash."""
    if _is_postgresql(db):
        db.execute(
            text("SELECT pg_advisory_xact_lock(CAST(:lock_id AS bigint))"),
            {"lock_id": _advisory_lock_id(file_hash)},
        )
        try:
            yield
        finally:
            # Releases the transaction-scoped advisory lock. A no-op after the caller commits.
            db.rollback()
    else:
        with _local_binary_lock(file_hash):
            yield


def _active_binary_reference_count(db: Session, file_path: str) -> int:
    """Counts non-deleted documents that still reference a stored binary."""
    return (
        db.query(Document)
        .filter(Document.file_path == file_path, Document.is_deleted.is_(False))
        .count()
    )


def delete_binary_if_unreferenced(
    db: Session,
    storage: DocumentStorageBackend,
    file_path: str,
    file_hash: str,
) -> bool:
    """
    Physically deletes a stored binary only when no active document references it.

    Returns True when the binary was unlinked, False when another active document still
    references it, when the file was already absent, or when removal failed. Callers must
    commit any soft-delete before invoking this so the reference count is authoritative.
    """
    if _is_postgresql(db):
        db.execute(
            text("SELECT pg_advisory_xact_lock(CAST(:lock_id AS bigint))"),
            {"lock_id": _advisory_lock_id(file_hash)},
        )
        try:
            if _active_binary_reference_count(db, file_path) > 0:
                logger.info(
                    "Retaining binary '%s'; another active document references it.", file_path
                )
                return False
            return _unlink_binary(storage, file_path)
        finally:
            db.rollback()

    with _local_binary_lock(file_hash):
        if _active_binary_reference_count(db, file_path) > 0:
            logger.info("Retaining binary '%s'; another active document references it.", file_path)
            return False
        return _unlink_binary(storage, file_path)


def _unlink_binary(storage: DocumentStorageBackend, file_path: str) -> bool:
    try:
        return storage.delete_file(file_path)
    except OSError as exc:
        logger.warning("Could not remove binary '%s': %s", file_path, exc)
        return False


def upload_document(
    db: Session,
    storage: DocumentStorageBackend,
    file_bytes: bytes,
    title: str,
    doc_type: str = "patient_record",
    doc_date: date | None = None,
    patient_id: str | None = None,
    current_user: User | None = None,
) -> tuple[Document, bool]:
    """
    Validates, deduplicates, stores, and registers a PDF document.
    Returns: (document_record, is_duplicate)
    """
    # 1. Validate PDF format and compute SHA-256
    is_valid, file_hash, err_msg = validate_pdf_file(file_bytes, filename=title)
    if not is_valid:
        raise Patient360Exception(
            message=err_msg,
            code="INVALID_DOCUMENT",
            status_code=400,
        )

    # 2. Enforce the document authorization scope at creation time.
    if patient_id:
        get_patient(db, patient_id)  # verify existence
        if current_user and not check_user_patient_access(db, current_user, patient_id, min_permission="write"):
            raise AuthorizationError(f"User is not authorized to upload documents for patient '{patient_id}'.")
    elif current_user is not None and not is_privileged_document_user(current_user):
        # New non-patient documents must not be created by regular users: without a patient
        # association there is no dossier boundary to authorize against.
        raise AuthorizationError(
            "Documents must be associated with an authorized patient dossier."
        )

    # 3. Check for existing document with identical SHA-256 hash for this patient (Idempotency)
    existing = (
        db.query(Document)
        .filter(
            Document.file_hash_sha256 == file_hash,
            Document.patient_id == patient_id,
            Document.is_deleted.is_(False),
        )
        .first()
    )
    if existing:
        logger.info(f"Duplicate document detected (Hash: {file_hash[:8]}). Returning existing ID: {existing.id}")
        return existing, True

    # 4-5. Save the physical file and insert metadata under a per-content lock. This prevents a
    # concurrent deletion from unlinking a content-addressed binary between the write and commit.
    with binary_write_lock(db, file_hash):
        try:
            rel_path = storage.save_file(file_bytes, file_hash)
        except OSError as exc:
            logger.error("Could not persist uploaded document to storage: %s", type(exc).__name__)
            raise Patient360Exception(
                message="Document storage is temporarily unavailable.",
                code="STORAGE_UNAVAILABLE",
                status_code=503,
            ) from exc

        doc = Document(
            patient_id=patient_id,
            title=title,
            file_path=rel_path,
            file_hash_sha256=file_hash,
            file_size_bytes=len(file_bytes),
            mime_type="application/pdf",
            doc_type=doc_type,
            doc_date=doc_date,
            ingestion_status="pending",
            version=1,
            is_deleted=False,
        )
        try:
            db.add(doc)
            db.commit()
        except Exception:
            # Metadata persistence failed. Only reclaim the binary when no other active document
            # (possibly for another patient) still references the same content-addressed path.
            db.rollback()
            delete_binary_if_unreferenced(db, storage, rel_path, file_hash)
            logger.error(
                "Could not persist document metadata; reconciled stored binary for hash %s.",
                file_hash[:8],
            )
            raise
    db.refresh(doc)

    # 6. Audit log
    if current_user:
        log_audit_event(
            db,
            action="DOCUMENT_UPLOAD",
            resource_type="documents",
            user_id=current_user.id,
            resource_id=doc.id,
            patient_id=patient_id,
            status="SUCCESS",
            details={"title": title, "file_hash": file_hash, "size": len(file_bytes)},
        )

    logger.info(f"Registered document '{title}' (ID: {doc.id}, Hash: {file_hash[:8]})")
    return doc, False


def get_document(db: Session, document_id: str, current_user: User | None = None) -> Document:
    """Retrieves document record after verifying authorization."""
    doc = db.query(Document).filter(Document.id == document_id, Document.is_deleted.is_(False)).first()
    if not doc:
        raise EntityNotFoundError(f"Document with ID '{document_id}' not found.")

    ensure_document_read_access(db, current_user, doc)

    return doc


def list_documents_for_patient(
    db: Session,
    patient_id: str,
    current_user: User | None = None,
    doc_type: str | None = None,
) -> list[Document]:
    """Lists all active documents for a patient after verifying read permission."""
    get_patient(db, patient_id)

    if current_user and not check_user_patient_access(db, current_user, patient_id, min_permission="read"):
        raise AuthorizationError(f"User is not authorized to access documents for patient '{patient_id}'.")

    query = db.query(Document).filter(Document.patient_id == patient_id, Document.is_deleted.is_(False))
    if doc_type:
        query = query.filter(Document.doc_type == doc_type)

    return query.order_by(Document.created_at.desc()).all()


def delete_document(
    db: Session,
    storage: DocumentStorageBackend,
    document_id: str,
    current_user: User,
) -> bool:
    """Soft deletes document record and reclaims its binary only when no active document uses it."""
    doc = get_document(db, document_id, current_user)

    ensure_document_write_access(db, current_user, doc)

    # Capture the identity and storage location before the commit expires the instance.
    doc_id = doc.id
    title = doc.title
    patient_id = doc.patient_id
    file_path = doc.file_path
    file_hash = doc.file_hash_sha256

    # Purge derived SQL chunks in the same transaction as the soft delete. Otherwise the chunks
    # remain queryable and can be rehydrated into the BM25 index after a restart.
    doc.is_deleted = True
    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).delete()
    db.commit()

    # Reclaim the binary only if no other active document references the shared content-addressed
    # file. Cleanup is best-effort: the soft-delete commit above is authoritative, and a binary
    # that is still referenced (or already missing) must never be removed here.
    if not delete_binary_if_unreferenced(db, storage, file_path, file_hash):
        logger.info(
            "Binary for deleted document %s retained (still referenced, missing, or unremovable).",
            doc_id,
        )
    try:
        from backend.retrieval.bm25 import get_bm25_registry
        from backend.vector.weaviate_store import get_weaviate_vector_store

        get_weaviate_vector_store().delete_document_chunks(document_id=doc_id, patient_id=patient_id)
        if patient_id:
            get_bm25_registry().delete_document_chunks(patient_id, doc_id)
    except Exception as vec_err:
        logger.warning(f"Vector/BM25 cleanup failed for deleted document {doc_id}: {vec_err}")

    log_audit_event(
        db,
        action="DOCUMENT_DELETED",
        resource_type="documents",
        user_id=current_user.id,
        resource_id=doc_id,
        patient_id=patient_id,
        status="SUCCESS",
        details={"title": title},
    )

    logger.info(f"Deleted document '{title}' (ID: {doc_id})")
    return True
