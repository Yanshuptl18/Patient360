"""Safe restoration of the curated synthetic demo documents.

The zero-cost deployment (Render Free) has no persistent disk: the document
storage directory is ephemeral and is emptied on every restart/redeploy. The PDF
binaries of the curated demo documents therefore live in the repository
(``demo_data/documents``) and are copied back into storage at startup.

Safety rules:
- Metadata is never created, updated, or deleted here. A missing Document row is
  reported, not invented.
- An existing binary is never overwritten.
- A document whose stored hash does not match the curated PDF is skipped (the
  operator must re-seed a fresh demo database instead of silently replacing data).
- Legacy documents whose ``file_path`` is not the content-addressed relative path
  are skipped.
- Weaviate is re-synchronized from SQL chunks (derived data) only when it is empty,
  or explicitly with ``force_vectors``.
"""

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from backend.documents.storage import DocumentStorageBackend
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.patient import Patient

logger = logging.getLogger(__name__)

DEMO_DATA_DIR = Path(__file__).resolve().parents[2] / "demo_data" / "documents"


@dataclass(frozen=True)
class DemoDocument:
    """A curated synthetic PDF shipped with the repository."""

    filename: str
    title: str
    patient_mrn: str | None
    doc_type: str


DEMO_DOCUMENTS: tuple[DemoDocument, ...] = (
    DemoDocument(
        filename="eleanor_echo_2023.pdf",
        title="Transthoracic Echocardiogram Report (2023)",
        patient_mrn="SYNTH-10001",
        doc_type="lab_report",
    ),
    DemoDocument(
        filename="eleanor_cardio_consult_2024.pdf",
        title="Cardio-Oncology Consultation Note (2024)",
        patient_mrn="SYNTH-10001",
        doc_type="patient_record",
    ),
    DemoDocument(
        filename="marcus_molecular_pathology.pdf",
        title="Comprehensive Molecular Pathology & NGS Report",
        patient_mrn="SYNTH-10002",
        doc_type="lab_report",
    ),
    DemoDocument(
        filename="marcus_oncology_followup.pdf",
        title="Thoracic Oncology Clinical Follow-Up Note",
        patient_mrn="SYNTH-10002",
        doc_type="patient_record",
    ),
    DemoDocument(
        filename="clara_nephrology_consult.pdf",
        title="Nephrology Consultation & Renal Function Assessment",
        patient_mrn="SYNTH-10003",
        doc_type="patient_record",
    ),
    DemoDocument(
        filename="arthur_intake_2021.pdf",
        title="Hospital Admission Intake Record (2021)",
        patient_mrn="SYNTH-10004",
        doc_type="patient_record",
    ),
    DemoDocument(
        filename="arthur_ed_anaphylaxis_2023.pdf",
        title="Emergency Department Encounter Note (2023)",
        patient_mrn="SYNTH-10004",
        doc_type="discharge_summary",
    ),
    DemoDocument(
        filename="flaura_trial_nejm_2018.pdf",
        title="FLAURA: Osimertinib in Untreated EGFR-Mutated Advanced NSCLC",
        patient_mrn=None,
        doc_type="research_paper",
    ),
    DemoDocument(
        filename="emperor_reduced_nejm_2020.pdf",
        title="EMPEROR-Reduced: Cardiovascular Outcomes with Empagliflozin in Heart Failure",
        patient_mrn=None,
        doc_type="research_paper",
    ),
    DemoDocument(
        filename="dapa_ckd_nejm_2020.pdf",
        title="DAPA-CKD: Dapagliflozin in Patients with Chronic Kidney Disease",
        patient_mrn=None,
        doc_type="research_paper",
    ),
)


def curated_pdf_path(entry: DemoDocument) -> Path:
    """Returns the repository path of a curated synthetic PDF."""
    return DEMO_DATA_DIR / entry.filename


def curated_pdf_bytes(entry: DemoDocument) -> bytes | None:
    """Returns the curated PDF bytes, or None when the asset is absent."""
    path = curated_pdf_path(entry)
    if not path.exists():
        return None
    return path.read_bytes()


def curated_pdf_sha256(entry: DemoDocument) -> str | None:
    """Returns the SHA-256 of the curated PDF (the storage content address)."""
    content = curated_pdf_bytes(entry)
    return hashlib.sha256(content).hexdigest() if content is not None else None


def _find_document(db: Session, entry: DemoDocument) -> Document | None:
    query = db.query(Document).filter(
        Document.title == entry.title,
        Document.is_deleted.is_(False),
    )
    if entry.patient_mrn is not None:
        query = query.join(Patient, Document.patient_id == Patient.id).filter(
            Patient.mrn_synthetic == entry.patient_mrn
        )
    else:
        query = query.filter(Document.patient_id.is_(None))
    document: Document | None = query.order_by(Document.created_at.asc()).first()
    return document


def _demo_documents(db: Session) -> list[Document]:
    found: list[Document] = []
    for entry in DEMO_DOCUMENTS:
        document = _find_document(db, entry)
        if document is not None:
            found.append(document)
    return found


def restore_demo_document_binaries(
    db: Session,
    storage: DocumentStorageBackend,
) -> dict[str, int]:
    """Copies missing curated PDFs into storage without touching metadata or existing files."""
    summary = {
        "restored": 0,
        "already_present": 0,
        "missing_metadata": 0,
        "hash_mismatch": 0,
        "legacy_path": 0,
        "storage_error": 0,
    }

    for entry in DEMO_DOCUMENTS:
        content = curated_pdf_bytes(entry)
        if content is None:
            logger.warning("Curated demo PDF '%s' is missing from the repository.", entry.filename)
            continue
        curated_hash = hashlib.sha256(content).hexdigest()
        expected_relative_path = f"{curated_hash[:2]}/{curated_hash}.pdf"

        document = _find_document(db, entry)
        if document is None:
            summary["missing_metadata"] += 1
            continue

        stored_path = (document.file_path or "").replace("\\", "/")
        if stored_path != expected_relative_path:
            summary["legacy_path"] += 1
            logger.warning(
                "Skipping demo restore for document %s: stored path is not the content-addressed "
                "path for the curated PDF (re-seed a fresh demo database).",
                document.id,
            )
            continue

        if document.file_hash_sha256 != curated_hash:
            summary["hash_mismatch"] += 1
            logger.warning(
                "Skipping demo restore for document %s: stored hash differs from the curated PDF.",
                document.id,
            )
            continue

        try:
            if storage.exists(stored_path):
                summary["already_present"] += 1
                continue
            written_path = storage.save_file(content, curated_hash)
        except OSError as exc:
            summary["storage_error"] += 1
            logger.warning(
                "Could not restore demo binary for document %s: %s",
                document.id,
                type(exc).__name__,
            )
            continue

        if written_path.replace("\\", "/") != stored_path:
            summary["storage_error"] += 1
            logger.warning(
                "Restored demo binary for document %s at an unexpected path.", document.id
            )
            continue
        summary["restored"] += 1

    return summary


def resync_demo_vectors(
    db: Session,
    vector_store: Any,
    *,
    force: bool = False,
) -> int:
    """Re-upserts SQL chunks of the demo documents into Weaviate when it is empty.

    Returns the number of chunks upserted. Failures are logged and reported as 0 so
    startup is never blocked by the vector store.
    """
    documents = [doc for doc in _demo_documents(db) if doc.patient_id]
    if not documents:
        return 0
    document_ids = [document.id for document in documents]
    raw_chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id.in_(document_ids))
        .all()
    )
    # Weaviate requires patient_id on every stored vector chunk; skip chunks without attribution
    # so shared non-patient research assets never abort patient vector synchronization.
    chunks = [
        chunk
        for chunk in raw_chunks
        if str((chunk.metadata_json or {}).get("patient_id") or "").strip()
    ]
    if not chunks:
        return 0

    try:
        if not force:
            stats = vector_store.get_collection_stats()
            if stats.get("status") == "UP" and int(stats.get("vectors_count") or 0) > 0:
                return 0
        upserted = int(vector_store.upsert_chunks(chunks))
    except Exception as exc:  # pragma: no cover - depends on external Weaviate
        logger.warning("Could not re-synchronize demo vectors: %s", type(exc).__name__)
        return 0

    logger.info("Re-synchronized %d demo vector chunk(s) into Weaviate.", upserted)
    return upserted


def restore_demo_assets(
    db: Session,
    storage: DocumentStorageBackend | None = None,
    vector_store: Any = None,
    *,
    force_vectors: bool = False,
) -> dict[str, int]:
    """Restores demo binaries and (when needed) Weaviate vectors. Never destructive."""
    from backend.documents.storage import get_storage

    active_storage = storage or get_storage()
    summary = restore_demo_document_binaries(db, active_storage)

    if vector_store is None:
        try:
            from backend.vector.weaviate_store import get_weaviate_vector_store

            vector_store = get_weaviate_vector_store()
        except Exception as exc:  # pragma: no cover - depends on external Weaviate
            logger.warning("Vector store unavailable during demo restore: %s", type(exc).__name__)
            vector_store = None

    summary["vectors_upserted"] = (
        resync_demo_vectors(db, vector_store, force=force_vectors)
        if vector_store is not None
        else 0
    )
    return summary


def main() -> None:  # pragma: no cover - operator entry point
    """Operator entry point: ``python -m backend.demo.restore [--force-vectors]``."""
    import sys

    from backend.core.database import SessionLocal

    force_vectors = "--force-vectors" in sys.argv[1:]
    with SessionLocal() as db:
        summary = restore_demo_assets(db, force_vectors=force_vectors)
    print(summary)


if __name__ == "__main__":  # pragma: no cover
    main()
