"""Document ingestion service coordinating extraction, normalization, and semantic chunking."""

import hashlib
import logging
import threading
import time
import uuid

from sqlalchemy.orm import Session

from backend.audit.service import log_audit_event
from backend.core.config import settings
from backend.core.exceptions import Patient360Exception
from backend.documents.service import ensure_document_write_access, get_document
from backend.documents.storage import DocumentStorageBackend, verify_file_integrity
from backend.ingestion.chunker import SemanticChunker
from backend.ingestion.extractor import extract_pages_from_pdf
from backend.ingestion.normalizer import normalize_clinical_text
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.user import User
from backend.retrieval.bm25 import BM25Document, get_bm25_registry
from backend.schemas.chunk import IngestionResponse
from backend.timeline.service import get_timeline_service
from backend.vector.weaviate_store import get_weaviate_vector_store

logger = logging.getLogger(__name__)

# Fixed-size lock striping bounds memory while preventing concurrent ingestions of the same
# document from interleaving SQL, vector-store, and BM25 writes within this process.
_INGESTION_LOCK_STRIPES = [threading.RLock() for _ in range(256)]


def _document_lock(document_id: str) -> threading.RLock:
    digest = hashlib.sha256(document_id.encode("utf-8")).digest()
    stripe = int.from_bytes(digest[:4], "big") % len(_INGESTION_LOCK_STRIPES)
    return _INGESTION_LOCK_STRIPES[stripe]


def _require_write_access(db: Session, user: User, document: Document) -> None:
    """Rejects ingestion/recovery callers without write scope on the document."""
    ensure_document_write_access(db, user, document)


def _audit_ingestion_failure(
    db: Session,
    resource_id: str,
    patient_id: str | None,
    current_user: User,
    error: str,
) -> None:
    """Best-effort failure audit that must not mask the original ingestion error."""
    try:
        log_audit_event(
            db,
            action="DOCUMENT_INGESTED",
            resource_type="documents",
            user_id=current_user.id,
            resource_id=resource_id,
            patient_id=patient_id,
            status="FAILURE",
            details={"error": error},
        )
    except Exception as audit_err:  # pragma: no cover - defensive logging path
        logger.warning("Could not persist ingestion failure audit event: %s", audit_err)


def ingest_document(
    db: Session,
    storage: DocumentStorageBackend,
    document_id: str,
    current_user: User,
) -> IngestionResponse:
    """
    Executes the ingestion pipeline for a stored PDF document:
    1. Verifies authorization and updates status to 'processing'.
    2. Reads binary file from storage.
    3. Extracts pages using PyMuPDF.
    4. Normalizes clinical text preserving decimals and units.
    5. Chunks text with exact physical page provenance and context headers.
    6. Idempotently replaces existing chunks in the database.
    7. Updates status to 'completed' and writes audit log.
    """
    with _document_lock(document_id):
        return _ingest_document_locked(
            db=db,
            storage=storage,
            document_id=document_id,
            current_user=current_user,
        )


def _ingest_document_locked(
    db: Session,
    storage: DocumentStorageBackend,
    document_id: str,
    current_user: User,
) -> IngestionResponse:
    """Runs the ingestion pipeline while the caller holds the per-document stripe lock."""
    doc = get_document(db, document_id=document_id, current_user=current_user)
    _require_write_access(db, current_user, doc)
    doc_id = doc.id
    doc_patient_id = doc.patient_id
    doc_title = doc.title

    # 1. Update status to 'processing'
    doc.ingestion_status = "processing"
    doc.error_message = None
    db.commit()
    db.refresh(doc)

    try:
        started_at = time.monotonic()
        timeout_seconds = settings.INGESTION_TIMEOUT_SECONDS

        def _check_timeout(stage: str) -> None:
            if (time.monotonic() - started_at) > timeout_seconds:
                raise TimeoutError(
                    f"Ingestion exceeded timeout of {timeout_seconds}s during {stage}."
                )

        # 2. Read physical PDF binary & verify stored integrity checksum
        pdf_bytes = storage.read_file(doc.file_path)
        if doc.file_hash_sha256 and not verify_file_integrity(pdf_bytes, doc.file_hash_sha256):
            raise Patient360Exception(
                message="Stored document binary failed SHA-256 integrity verification.",
                code="CHECKSUM_MISMATCH",
                status_code=500,
            )
        _check_timeout("storage_read")

        # 3. Extract pages with PyMuPDF (and OCR for scanned pages when available)
        pages = extract_pages_from_pdf(pdf_bytes)
        _check_timeout("page_extraction")

        # Fail honestly rather than marking image-only PDFs as completed with zero extracted text.
        non_empty_pages = [p for p in pages if p.text and p.text.strip()]
        ocr_blocked_pages = [
            p for p in pages if p.is_ocr and p.ocr_status in {"unavailable", "failed", "timeout"}
        ]
        if not non_empty_pages and ocr_blocked_pages:
            statuses = sorted({p.ocr_status for p in ocr_blocked_pages})
            status_label = ", ".join(statuses)
            raise Patient360Exception(
                message=(
                    f"Scanned image-only PDF could not be extracted because OCR status was: {status_label}. "
                    "Install/enable Tesseract OCR or upload a searchable text PDF."
                ),
                code="OCR_UNAVAILABLE" if "unavailable" in statuses else "OCR_FAILED",
                status_code=422,
            )

        # 4. Normalize clinical text for each page
        for page in pages:
            page.text = normalize_clinical_text(page.text)

        # 5. Chunk pages with SemanticChunker
        chunker = SemanticChunker(chunk_size=512, chunk_overlap=64)
        doc_date_str = doc.doc_date.isoformat() if doc.doc_date else None
        generated_chunks = chunker.chunk_pages(
            pages=pages,
            doc_title=doc.title,
            doc_date=doc_date_str,
            doc_type=doc.doc_type,
            patient_id=doc.patient_id,
        )
        _check_timeout("chunking")

        # 6. Idempotently clear existing chunks for this document in SQL, Vector Store, and BM25 Index
        doc.ingestion_status = "indexing"
        db.commit()
        db.refresh(doc)

        db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
        vector_store = get_weaviate_vector_store()
        vector_store.delete_document_chunks(document_id=doc.id, patient_id=doc.patient_id)
        if doc.patient_id:
            bm25_registry = get_bm25_registry()
            bm25_registry.delete_document_chunks(doc.patient_id, doc.id)

        # 7. Insert new chunks in SQL with deterministic chunk IDs
        total_tokens = 0
        inserted_chunks: list[DocumentChunk] = []
        for gen in generated_chunks:
            chunk_id = str(uuid.uuid5(uuid.NAMESPACE_OID, f"{doc.id}_p{gen.page_number}_c{gen.chunk_index}"))
            chunk_rec = DocumentChunk(
                id=chunk_id,
                document_id=doc.id,
                chunk_index=gen.chunk_index,
                page_number=gen.page_number,
                content=gen.content,
                raw_content=gen.raw_content,
                token_count=gen.token_count,
                metadata_json=gen.metadata,
            )
            db.add(chunk_rec)
            inserted_chunks.append(chunk_rec)
            total_tokens += gen.token_count

        db.commit()
        for c in inserted_chunks:
            db.refresh(c)

        # 8. Index into Weaviate Vector Store and In-Memory BM25 Index
        vector_store.upsert_chunks(inserted_chunks)
        if doc.patient_id:
            bm25_registry = get_bm25_registry()
            bm25_docs = [
                BM25Document(
                    chunk_id=c.id,
                    document_id=c.document_id,
                    patient_id=doc.patient_id,
                    page_number=c.page_number,
                    chunk_index=c.chunk_index,
                    content=c.content,
                    raw_content=c.raw_content,
                    doc_title=doc.title,
                    doc_type=doc.doc_type,
                    doc_date=str(doc.doc_date) if doc.doc_date else None,
                )
                for c in inserted_chunks
            ]
            bm25_registry.index_chunks(doc.patient_id, bm25_docs)

            # Auto-extract longitudinal clinical events
            try:
                timeline_svc = get_timeline_service()
                timeline_svc.extract_events_for_patient(db, patient_id=doc.patient_id, document_ids=[doc.id])
            except Exception as t_err:
                logger.warning(f"Could not auto-extract timeline events for document {doc.id}: {t_err}")

        # 9. Mark document completed
        doc.ingestion_status = "completed"
        doc.error_message = None
        db.commit()
        db.refresh(doc)

        # 9. Audit event. Best-effort: the document is already fully indexed and must not be
        # rolled back and marked failed just because the audit write failed.
        try:
            log_audit_event(
                db,
                action="DOCUMENT_INGESTED",
                resource_type="documents",
                user_id=current_user.id,
                resource_id=doc.id,
                patient_id=doc.patient_id,
                status="SUCCESS",
                details={
                    "chunk_count": len(generated_chunks),
                    "total_tokens": total_tokens,
                    "pages_processed": len(pages),
                },
            )
        except Exception as audit_err:  # pragma: no cover - defensive logging path
            logger.warning("Could not persist ingestion success audit event: %s", audit_err)

        logger.info(
            f"Document '{doc.title}' ({doc.id}) ingested: {len(generated_chunks)} chunks, "
            f"{total_tokens} tokens across {len(pages)} pages."
        )

        return IngestionResponse(
            document_id=doc.id,
            status="completed",
            chunk_count=len(generated_chunks),
            total_tokens=total_tokens,
            pages_processed=len(pages),
            message=f"Successfully extracted {len(generated_chunks)} semantic chunks across {len(pages)} pages.",
        )

    except FileNotFoundError as err:
        logger.error(
            "Original PDF for document '%s' (%s) is missing from storage: %s",
            doc_title,
            doc_id,
            err,
        )
        db.rollback()
        db.query(Document).filter(Document.id == doc_id).update(
            {
                Document.ingestion_status: "failed",
                Document.error_message: "Original PDF file is missing from storage; re-upload the document.",
            }
        )
        db.commit()
        _audit_ingestion_failure(
            db, doc_id, doc_patient_id, current_user, "Original PDF file is missing from storage."
        )
        raise Patient360Exception(
            message="Original PDF file is missing from storage.",
            code="FILE_MISSING",
            status_code=404,
        ) from err

    except Exception as err:
        logger.error("Failed to ingest document '%s' (%s): %s", doc_title, doc_id, err, exc_info=True)
        # A failed commit leaves the session in a pending-rollback state. Roll back before
        # issuing cleanup queries, otherwise the cleanup itself fails and the document is left
        # marked recovery_required even when cleanup would have succeeded.
        db.rollback()

        cleanup_succeeded = True
        try:
            db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).delete()
            vector_store = get_weaviate_vector_store()
            vector_store.delete_document_chunks(document_id=doc_id, patient_id=doc_patient_id)
            if doc_patient_id:
                get_bm25_registry().delete_document_chunks(doc_patient_id, doc_id)
        except Exception as cleanup_err:
            cleanup_succeeded = False
            logger.warning(
                "Cleanup after failed ingestion for document %s encountered error: %s",
                doc_id,
                cleanup_err,
            )

        db.query(Document).filter(Document.id == doc_id).update(
            {
                Document.ingestion_status: "failed" if cleanup_succeeded else "recovery_required",
                Document.error_message: str(err),
            }
        )
        db.commit()

        _audit_ingestion_failure(db, doc_id, doc_patient_id, current_user, str(err))

        raise Patient360Exception(
            message=f"Document ingestion failed: {err}",
            code="INGESTION_FAILED",
            status_code=500,
        ) from err


def recover_document(
    db: Session,
    storage: DocumentStorageBackend,
    document_id: str,
    current_user: User,
) -> IngestionResponse:
    """
    Recovers a failed, corrupted, or recovery-required document:
    1. Verifies authorization for the document.
    2. Purges any orphaned chunks from SQL, Vector Store, and BM25 index.
    3. Resets status to 'pending'.
    4. Re-triggers ingest_document.
    5. Logs audit event DOCUMENT_RECOVERED.
    """
    with _document_lock(document_id):
        doc = get_document(db, document_id=document_id, current_user=current_user)
        _require_write_access(db, current_user, doc)

        # Purge any partial indices
        db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
        vector_store = get_weaviate_vector_store()
        vector_store.delete_document_chunks(document_id=doc.id, patient_id=doc.patient_id)
        if doc.patient_id:
            get_bm25_registry().delete_document_chunks(doc.patient_id, doc.id)

        doc.ingestion_status = "pending"
        doc.error_message = None
        db.commit()
        db.refresh(doc)

        result = ingest_document(
            db=db,
            storage=storage,
            document_id=document_id,
            current_user=current_user,
        )

    log_audit_event(
        db,
        action="DOCUMENT_RECOVERED",
        resource_type="documents",
        user_id=current_user.id,
        resource_id=doc.id,
        patient_id=doc.patient_id,
        status="SUCCESS",
        details={"re_ingested_chunks": result.chunk_count},
    )

    return result
