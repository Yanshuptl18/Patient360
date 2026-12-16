"""Document management and file upload API endpoints."""

import contextlib
import io
from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db
from backend.core.config import settings
from backend.core.exceptions import Patient360Exception
from backend.documents.service import (
    delete_document,
    get_document,
    list_documents_for_patient,
    upload_document,
)
from backend.documents.storage import get_storage
from backend.ingestion.service import ingest_document, recover_document
from backend.jobs.service import (
    enqueue_ingestion_job,
    get_ingestion_job,
    retry_ingestion_job,
)
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.user import User
from backend.schemas.chunk import ChunkResponse, IngestionResponse
from backend.schemas.document import (
    DocumentResponse,
    DocumentUploadResponse,
    IngestionJobResponse,
)

router = APIRouter()

_UPLOAD_READ_CHUNK_BYTES = 1024 * 1024


def _content_disposition(title: str) -> str:
    """Builds a header-safe Content-Disposition value with an RFC 5987 UTF-8 filename.

    Document titles are user-controlled. Quotes, backslashes, path separators, and CR/LF are
    stripped so a crafted title cannot terminate the header or inject a second header.
    """
    cleaned = "".join(
        char for char in title if char.isprintable() and char not in {'"', "\\", "/", "\r", "\n"}
    ).strip()
    cleaned = cleaned[:180] or "document.pdf"
    ascii_fallback = cleaned.encode("ascii", "replace").decode("ascii").replace('"', "_")
    encoded = quote(cleaned, safe="")
    return f"inline; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded}"


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Reads an upload in bounded chunks, rejecting as soon as the byte limit is exceeded."""
    buffer = bytearray()
    while chunk := await file.read(_UPLOAD_READ_CHUNK_BYTES):
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise Patient360Exception(
                message=(
                    f"File size exceeds maximum permitted limit of "
                    f"{settings.MAX_UPLOAD_SIZE_MB} MB."
                ),
                code="FILE_TOO_LARGE",
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )
    return bytes(buffer)


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_pdf_document(
    file: Annotated[UploadFile, File(description="Binary PDF file to upload")],
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    patient_id: Annotated[str | None, Form()] = None,
    title: Annotated[str | None, Form()] = None,
    doc_type: Annotated[str, Form()] = "patient_record",
    doc_date: Annotated[date | None, Form()] = None,
) -> DocumentUploadResponse:
    """
    Accepts multipart upload of a PDF document:
    1. Validates file size (<= 25 MB).
    2. Validates magic bytes (%PDF-).
    3. Enforces server-side patient access authorization.
    4. Computes SHA-256 and handles idempotent duplicate uploads.
    5. Saves file to partitioned local storage.
    """
    if not patient_id:
        raise Patient360Exception(
            message="Documents must be associated with a patient dossier.",
            code="PATIENT_REQUIRED",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    try:
        file_bytes = await _read_upload_bounded(file, max_bytes)
    finally:
        # Release the parser's spooled temporary file promptly, including on size rejection.
        with contextlib.suppress(Exception):
            await file.close()
    doc_title = title.strip() if title and title.strip() else (file.filename or "Untitled_Document.pdf")

    storage = get_storage()
    doc_record, is_duplicate = upload_document(
        db=db,
        storage=storage,
        file_bytes=file_bytes,
        title=doc_title,
        doc_type=doc_type,
        doc_date=doc_date,
        patient_id=patient_id,
        current_user=current_user,
    )

    msg = "Duplicate document detected; referenced existing record." if is_duplicate else "Document accepted and stored for indexing."

    return DocumentUploadResponse(
        document_id=doc_record.id,
        status=doc_record.ingestion_status,
        message=msg,
        file_hash_sha256=doc_record.file_hash_sha256,
        file_size_bytes=doc_record.file_size_bytes,
    )


@router.get("", response_model=list[DocumentResponse])
def get_documents(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    patient_id: Annotated[str | None, Query()] = None,
    doc_type: Annotated[str | None, Query()] = None,
) -> list[DocumentResponse]:
    """
    Lists documents authorized for the current user.
    If patient_id is provided, checks authorization for that patient.
    """
    if patient_id:
        docs = list_documents_for_patient(
            db, patient_id=patient_id, current_user=current_user, doc_type=doc_type
        )
    else:
        # If no patient_id specified and admin/hospital_admin, return all facility docs; otherwise return empty
        if current_user.role in ("admin", "hospital_admin"):
            query = db.query(Document).filter(Document.is_deleted.is_(False))
            if doc_type:
                query = query.filter(Document.doc_type == doc_type)
            docs = query.order_by(Document.created_at.desc()).all()
        else:
            docs = []

    return [DocumentResponse.model_validate(d) for d in docs]


@router.get("/{id}", response_model=DocumentResponse)
def get_document_by_id(
    id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> DocumentResponse:
    """Retrieves document metadata by ID, enforcing patient authorization."""
    doc = get_document(db, document_id=id, current_user=current_user)
    return DocumentResponse.model_validate(doc)


@router.get("/{id}/download")
def download_document_file(
    id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> StreamingResponse:
    """
    Streams the original binary PDF file.
    Enforces server-side authorization check before reading disk.
    """
    doc = get_document(db, document_id=id, current_user=current_user)
    storage = get_storage()

    try:
        content = storage.read_file(doc.file_path)
    except FileNotFoundError as err:
        raise Patient360Exception(
            message="Document binary file missing from storage.",
            code="FILE_MISSING",
            status_code=404,
        ) from err
    except OSError as err:
        raise Patient360Exception(
            message="Document storage is temporarily unavailable.",
            code="STORAGE_UNAVAILABLE",
            status_code=503,
        ) from err

    headers = {
        "Content-Disposition": _content_disposition(doc.title),
        "Content-Type": doc.mime_type,
    }
    return StreamingResponse(io.BytesIO(content), media_type=doc.mime_type, headers=headers)


@router.delete("/{id}", status_code=status.HTTP_200_OK)
def remove_document(
    id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict[str, str]:
    """Soft deletes document and unlinks physical file from storage."""
    storage = get_storage()
    delete_document(db, storage=storage, document_id=id, current_user=current_user)
    return {"status": "DOCUMENT_DELETED"}


@router.post("/{id}/ingest", response_model=IngestionResponse, status_code=status.HTTP_200_OK)
def trigger_document_ingestion(
    id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> IngestionResponse:
    """
    Triggers PyMuPDF extraction, clinical normalization, and semantic chunking.
    Transitions status: pending -> processing -> indexing -> completed.
    """
    storage = get_storage()
    return ingest_document(db=db, storage=storage, document_id=id, current_user=current_user)


@router.post("/{id}/recover", response_model=IngestionResponse, status_code=status.HTTP_200_OK)
def trigger_document_recovery(
    id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> IngestionResponse:
    """
    Administrative and clinician recovery endpoint for failed or incomplete document ingestion.
    Purges orphaned chunks from SQL, Vector, and BM25 and re-executes ingestion cleanly.
    """
    storage = get_storage()
    return recover_document(db=db, storage=storage, document_id=id, current_user=current_user)


@router.post("/{id}/ingest-async", response_model=IngestionJobResponse, status_code=status.HTTP_202_ACCEPTED)
def trigger_document_ingestion_async(
    id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> IngestionJobResponse:
    """Enqueues asynchronous document ingestion job into worker queue."""
    storage = get_storage()
    job = enqueue_ingestion_job(db=db, storage=storage, document_id=id, current_user=current_user)
    return IngestionJobResponse.model_validate(job)


@router.get("/jobs/{job_id}", response_model=IngestionJobResponse)
def get_ingestion_job_status(
    job_id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> IngestionJobResponse:
    """Retrieves status and progress of an asynchronous document ingestion job."""
    job = get_ingestion_job(db=db, job_id=job_id, current_user=current_user)
    return IngestionJobResponse.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=IngestionJobResponse)
def retry_failed_ingestion_job(
    job_id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> IngestionJobResponse:
    """Retries a failed or dead-letter document ingestion job."""
    storage = get_storage()
    job = retry_ingestion_job(db=db, storage=storage, job_id=job_id, current_user=current_user)
    return IngestionJobResponse.model_validate(job)


@router.get("/{id}/chunks", response_model=list[ChunkResponse])
def get_document_chunks(
    id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[ChunkResponse]:
    """
    Retrieves all extracted chunks with exact page-level provenance.
    Verifies user authorization for the underlying patient dossier.
    """
    # Verify authorization
    get_document(db, document_id=id, current_user=current_user)

    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == id)
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )
    return [ChunkResponse.model_validate(c) for c in chunks]
