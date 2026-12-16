"""Document ingestion service coordinating extraction, normalization, and semantic chunking."""

import logging
import uuid

from sqlalchemy.orm import Session

from backend.audit.service import log_audit_event
from backend.core.exceptions import Patient360Exception
from backend.documents.service import get_document
from backend.documents.storage import DocumentStorageBackend
from backend.ingestion.chunker import SemanticChunker
from backend.ingestion.extractor import extract_pages_from_pdf
from backend.ingestion.normalizer import normalize_clinical_text
from backend.models.chunk import DocumentChunk
from backend.models.user import User
from backend.retrieval.bm25 import BM25Document, get_bm25_registry
from backend.schemas.chunk import IngestionResponse
from backend.timeline.service import get_timeline_service
from backend.vector.store import get_vector_store

logger = logging.getLogger(__name__)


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
    doc = get_document(db, document_id=document_id, current_user=current_user)

    # 1. Update status to 'processing'
    doc.ingestion_status = "processing"
    doc.error_message = None
    db.commit()
    db.refresh(doc)

    try:
        # 2. Read physical PDF binary
        pdf_bytes = storage.read_file(doc.file_path)

        # 3. Extract pages with PyMuPDF
        pages = extract_pages_from_pdf(pdf_bytes)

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

        # 6. Idempotently clear existing chunks for this document in SQL, Vector Store, and BM25 Index
        doc.ingestion_status = "indexing"
        db.commit()
        db.refresh(doc)

        db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
        vector_store = get_vector_store()
        vector_store.delete_document_chunks(doc.id)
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

        # 8. Index into Qdrant Vector Store and In-Memory BM25 Index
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

        # 9. Audit event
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

    except Exception as err:
        logger.error(f"Failed to ingest document '{doc.title}' ({doc.id}): {err}", exc_info=True)
        # Rollback and clean up partial state to maintain relational and vector store consistency
        cleanup_succeeded = True
        try:
            db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
            vector_store = get_vector_store()
            vector_store.delete_document_chunks(doc.id)
            if doc.patient_id:
                get_bm25_registry().delete_document_chunks(doc.patient_id, doc.id)
        except Exception as cleanup_err:
            cleanup_succeeded = False
            logger.warning(f"Cleanup after failed ingestion for document {doc.id} encountered error: {cleanup_err}")

        doc.ingestion_status = "failed" if cleanup_succeeded else "recovery_required"
        doc.error_message = str(err)
        db.commit()

        log_audit_event(
            db,
            action="DOCUMENT_INGESTED",
            resource_type="documents",
            user_id=current_user.id,
            resource_id=doc.id,
            patient_id=doc.patient_id,
            status="FAILURE",
            details={"error": str(err)},
        )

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
    doc = get_document(db, document_id=document_id, current_user=current_user)

    # Purge any partial indices
    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
    vector_store = get_vector_store()
    vector_store.delete_document_chunks(doc.id)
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
