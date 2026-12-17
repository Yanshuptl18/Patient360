"""Phase 9D zero-cost deployment tests.

Verifies the Render Free architecture: ephemeral storage is acknowledged but never
described as persistent, curated synthetic PDFs are shipped in the repository, and
their restoration is idempotent and non-destructive. Weaviate re-synchronization is
driven from SQL chunks.
"""

import hashlib
import uuid
from datetime import date
from pathlib import Path

import yaml
from sqlalchemy.orm import Session

from backend.api.v1 import health as health_module
from backend.demo import restore as demo_restore
from backend.documents.storage import DocumentStorage
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.patient import Patient


def _make_patient(db: Session, mrn: str) -> Patient:
    patient = Patient(
        mrn_synthetic=mrn,
        first_name="Synthetic",
        last_name="Demo",
        date_of_birth=date(1980, 1, 1),
        gender="other",
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient


def _isolated_manifest(monkeypatch) -> demo_restore.DemoDocument:
    """Uses a real curated PDF with unique title/MRN so the shared test DB stays isolated."""
    entry = demo_restore.DemoDocument(
        filename="eleanor_echo_2023.pdf",
        title=f"Isolated demo document {uuid.uuid4().hex}",
        patient_mrn=f"SYNTH-9D-{uuid.uuid4().hex[:8]}",
        doc_type="patient_record",
    )
    monkeypatch.setattr(demo_restore, "DEMO_DOCUMENTS", (entry,))
    return entry


def _make_document(
    db: Session,
    entry: demo_restore.DemoDocument,
    *,
    file_path: str | None = None,
    file_hash: str | None = None,
) -> Document:
    content = demo_restore.curated_pdf_bytes(entry)
    assert content is not None
    curated_hash = hashlib.sha256(content).hexdigest()
    patient = _make_patient(db, entry.patient_mrn or f"SYNTH-9D-{uuid.uuid4().hex[:8]}")
    document = Document(
        patient_id=patient.id if entry.patient_mrn else None,
        title=entry.title,
        file_path=file_path or f"{curated_hash[:2]}/{curated_hash}.pdf",
        file_hash_sha256=file_hash or curated_hash,
        file_size_bytes=len(content),
        mime_type="application/pdf",
        doc_type=entry.doc_type,
        ingestion_status="completed",
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def test_curated_demo_pdfs_are_committed() -> None:
    assert demo_restore.DEMO_DOCUMENTS
    for entry in demo_restore.DEMO_DOCUMENTS:
        path = demo_restore.curated_pdf_path(entry)
        assert path.exists(), entry.filename
        content = path.read_bytes()
        assert content.startswith(b"%PDF-"), entry.filename
        assert len(content) < 200_000, entry.filename


def test_missing_demo_binary_is_restored_idempotently(
    db: Session, tmp_path: Path, monkeypatch
) -> None:
    entry = _isolated_manifest(monkeypatch)
    document = _make_document(db, entry)
    storage = DocumentStorage(base_dir=tmp_path)

    first = demo_restore.restore_demo_document_binaries(db, storage)
    assert first["restored"] == 1
    assert (tmp_path / document.file_path).read_bytes() == demo_restore.curated_pdf_bytes(entry)

    second = demo_restore.restore_demo_document_binaries(db, storage)
    assert second["restored"] == 0
    assert second["already_present"] == 1


def test_existing_demo_binary_is_never_overwritten(
    db: Session, tmp_path: Path, monkeypatch
) -> None:
    entry = _isolated_manifest(monkeypatch)
    document = _make_document(db, entry)
    storage = DocumentStorage(base_dir=tmp_path)
    target = tmp_path / document.file_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"do-not-overwrite")

    summary = demo_restore.restore_demo_document_binaries(db, storage)

    assert summary["already_present"] == 1
    assert summary["restored"] == 0
    assert target.read_bytes() == b"do-not-overwrite"


def test_hash_mismatch_and_legacy_paths_are_skipped(
    db: Session, tmp_path: Path, monkeypatch
) -> None:
    entry = _isolated_manifest(monkeypatch)
    _make_document(db, entry, file_hash="0" * 64)
    storage = DocumentStorage(base_dir=tmp_path)

    summary = demo_restore.restore_demo_document_binaries(db, storage)
    assert summary["hash_mismatch"] == 1
    assert summary["restored"] == 0

    entry_legacy = demo_restore.DemoDocument(
        filename="eleanor_echo_2023.pdf",
        title=f"Legacy demo document {uuid.uuid4().hex}",
        patient_mrn=f"SYNTH-9D-{uuid.uuid4().hex[:8]}",
        doc_type="patient_record",
    )
    monkeypatch.setattr(demo_restore, "DEMO_DOCUMENTS", (entry_legacy,))
    _make_document(db, entry_legacy, file_path="C:/legacy/absolute.pdf")

    legacy_summary = demo_restore.restore_demo_document_binaries(db, storage)
    assert legacy_summary["legacy_path"] == 1
    assert legacy_summary["restored"] == 0


def test_missing_metadata_is_reported_not_invented(
    db: Session, tmp_path: Path, monkeypatch
) -> None:
    _isolated_manifest(monkeypatch)
    before = db.query(Document).count()
    storage = DocumentStorage(base_dir=tmp_path)

    summary = demo_restore.restore_demo_document_binaries(db, storage)

    assert summary["missing_metadata"] == 1
    assert summary["restored"] == 0
    assert db.query(Document).count() == before


class _FakeVectorStore:
    def __init__(self, vectors_count: int) -> None:
        self.vectors_count = vectors_count
        self.upserted: list[DocumentChunk] = []

    def get_collection_stats(self) -> dict[str, object]:
        return {"status": "UP", "vectors_count": self.vectors_count}

    def upsert_chunks(self, chunks: list[DocumentChunk]) -> int:
        self.upserted = list(chunks)
        return len(chunks)


def test_vector_resync_only_when_empty_or_forced(db: Session, monkeypatch) -> None:
    entry = _isolated_manifest(monkeypatch)
    document = _make_document(db, entry)
    for index in range(2):
        db.add(
            DocumentChunk(
                document_id=document.id,
                chunk_index=index,
                page_number=1,
                content=f"Synthetic chunk {index}",
                raw_content=f"Synthetic chunk {index}",
                token_count=3,
                metadata_json={"patient_id": document.patient_id},
            )
        )
    db.commit()

    empty_store = _FakeVectorStore(0)
    assert demo_restore.resync_demo_vectors(db, empty_store) == 2
    assert len(empty_store.upserted) == 2

    populated_store = _FakeVectorStore(10)
    assert demo_restore.resync_demo_vectors(db, populated_store) == 0
    assert populated_store.upserted == []

    forced_store = _FakeVectorStore(10)
    assert demo_restore.resync_demo_vectors(db, forced_store, force=True) == 2


def test_vector_resync_skips_non_patient_research_documents(db: Session, monkeypatch) -> None:
    """Shared research documents without patient_id must not abort patient vector resync."""
    patient_entry = demo_restore.DemoDocument(
        filename="eleanor_echo_2023.pdf",
        title="Patient Echo Report",
        patient_mrn=f"SYNTH-RESYNC-{uuid.uuid4().hex[:8]}",
        doc_type="lab_report",
    )
    research_entry = demo_restore.DemoDocument(
        filename="flaura_trial_nejm_2018.pdf",
        title="FLAURA Research Trial",
        patient_mrn=None,
        doc_type="research_paper",
    )
    monkeypatch.setattr(demo_restore, "DEMO_DOCUMENTS", (patient_entry, research_entry))

    p_doc = _make_document(db, patient_entry)
    r_doc = _make_document(db, research_entry)
    db.add(
        DocumentChunk(
            document_id=p_doc.id,
            chunk_index=0,
            page_number=1,
            content="Patient clinical evidence",
            raw_content="Patient clinical evidence",
            token_count=3,
            metadata_json={"patient_id": p_doc.patient_id},
        )
    )
    db.add(
        DocumentChunk(
            document_id=r_doc.id,
            chunk_index=0,
            page_number=1,
            content="Shared trial evidence without patient_id",
            raw_content="Shared trial evidence without patient_id",
            token_count=5,
            metadata_json={},
        )
    )
    db.commit()

    store = _FakeVectorStore(0)
    assert demo_restore.resync_demo_vectors(db, store) == 1
    assert len(store.upserted) == 1
    assert store.upserted[0].document_id == p_doc.id


def test_acknowledged_ephemeral_storage_is_reported_honestly(monkeypatch) -> None:
    monkeypatch.setattr(health_module.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(health_module.settings, "STORAGE_MODE", "ephemeral")
    monkeypatch.setattr(health_module.settings, "EPHEMERAL_STORAGE_ACKNOWLEDGED", True)

    is_healthy, _, message = health_module.check_storage_health()

    assert is_healthy is True
    assert "Ephemeral" in message
    assert "NOT durable" in message
    assert "Persistent document storage" not in message


def test_render_blueprint_is_zero_cost_and_does_not_claim_persistence() -> None:
    text = Path("render.yaml").read_text(encoding="utf-8")
    blueprint = yaml.safe_load(text)
    service = blueprint["services"][0]

    assert "disk" not in service
    assert "/var/data" not in text

    env = {item["key"]: item.get("value") for item in service["envVars"]}
    assert env["STORAGE_MODE"] == "ephemeral"
    assert env["STORAGE_LOCAL_PATH"] == "/tmp/patient360_documents"
    assert env["EPHEMERAL_STORAGE_ACKNOWLEDGED"] == "true"
    assert env["DEMO_ACCOUNTS_ENABLED"] == "true"
    assert service["plan"] == "free"
