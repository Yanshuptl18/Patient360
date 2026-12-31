"""Part E: Isolated staging verification of authenticated document and human-approval mutations.

Runs strictly against an isolated temporary SQLite DB, local temp storage, and in-process test
client — NEVER touches production Neon, Weaviate Cloud, or Render.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.auth.service import get_user_by_email
from backend.core.config import settings
from backend.models.audit import AuditLog
from backend.models.document import Document
from backend.models.patient import Patient


def _make_pdf(text: str = "Staging verification clinical note: BP 126/80 mmHg.") -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text)
    data = bytes(doc.tobytes())
    doc.close()
    return data


def _create_isolated_patient(db: Session) -> Patient:
    p = Patient(
        id=str(uuid.uuid4()),
        mrn_synthetic=f"STG-{uuid.uuid4().hex[:6].upper()}",
        first_name="Staging",
        last_name="Fixture",
        date_of_birth=date(1975, 4, 12),
        gender="Female",
        primary_condition="Hypertension",
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def test_staging_document_mutation_lifecycle_and_isolation(
    client: TestClient,
    db: Session,
    tmp_path: Path,
    monkeypatch,
    admin_headers: dict[str, str],
    researcher_headers: dict[str, str],
    patient_headers: dict[str, str],
) -> None:
    """Tests upload, metadata, ingest, download, duplicate dedup, isolation, and deletion."""
    from backend.documents.storage import DocumentStorage

    sample_patient = _create_isolated_patient(db)
    storage = DocumentStorage(base_dir=tmp_path)
    monkeypatch.setattr("backend.api.v1.documents.get_storage", lambda: storage)

    # Unauthenticated request rejected
    assert client.get(f"/api/v1/documents?patient_id={sample_patient.id}").status_code == 401

    # Upload PDF
    pdf_bytes = _make_pdf()
    up_resp = client.post(
        "/api/v1/documents/upload",
        headers=admin_headers,
        data={"patient_id": sample_patient.id, "title": "Staging Lab Summary", "doc_type": "lab_report"},
        files={"file": ("staging_lab.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_resp.status_code == 202, up_resp.text
    doc_id = up_resp.json()["document_id"]

    # Duplicate upload is idempotent
    dup_resp = client.post(
        "/api/v1/documents/upload",
        headers=admin_headers,
        data={"patient_id": sample_patient.id, "title": "Staging Lab Summary", "doc_type": "lab_report"},
        files={"file": ("staging_lab.pdf", pdf_bytes, "application/pdf")},
    )
    assert dup_resp.status_code == 202
    assert dup_resp.json()["document_id"] == doc_id
    assert "Duplicate" in dup_resp.json()["message"]

    # Metadata retrieval
    meta = client.get(f"/api/v1/documents/{doc_id}", headers=admin_headers)
    assert meta.status_code == 200
    assert meta.json()["ingestion_status"] == "pending"

    # Cross-user isolation: unassigned patient/researcher cannot access sample_patient's document
    assert client.get(f"/api/v1/documents/{doc_id}", headers=patient_headers).status_code in (403, 404)
    assert client.get(f"/api/v1/documents/{doc_id}/download", headers=patient_headers).status_code in (403, 404)
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=patient_headers).status_code in (403, 404)
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=researcher_headers).status_code in (403, 404)

    # Ingest document
    ing_resp = client.post(f"/api/v1/documents/{doc_id}/ingest", headers=admin_headers)
    assert ing_resp.status_code == 200, ing_resp.text
    assert ing_resp.json()["status"] == "completed"
    assert ing_resp.json()["chunk_count"] >= 1

    # Download binary and verify exact content match
    dl = client.get(f"/api/v1/documents/{doc_id}/download", headers=admin_headers)
    assert dl.status_code == 200
    assert dl.content == pdf_bytes

    # Deletion failure handling: simulate storage unlink OSError; soft-delete must still stay consistent
    doc_row = db.query(Document).filter(Document.id == doc_id).one()
    rel_path = doc_row.file_path
    assert storage.exists(rel_path) is True
    with patch.object(DocumentStorage, "delete_file", side_effect=OSError("simulated disk error")):
        del_resp = client.delete(f"/api/v1/documents/{doc_id}", headers=admin_headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "DOCUMENT_DELETED"
    # Deleted document is no longer visible
    assert client.get(f"/api/v1/documents/{doc_id}", headers=admin_headers).status_code == 404


def test_staging_human_approval_workflow_and_audit(
    client: TestClient,
    db: Session,
    admin_headers: dict[str, str],
    patient_headers: dict[str, str],
) -> None:
    """Tests agent run -> awaiting_approval -> unauthorized reject -> approve -> duplicate reject -> audit."""
    sample_patient = _create_isolated_patient(db)

    # Start bounded workflow
    start = client.post(
        "/api/v1/agents/runs",
        headers=admin_headers,
        json={"patient_id": sample_patient.id, "query": "Summarize current medications and potential conflicts."},
    )
    assert start.status_code in (200, 201, 202), start.text
    run_id = start.json()["run_id"]
    assert start.json()["status"] == "awaiting_approval"
    assert start.json()["approval_status"] == "pending"

    # Unauthorized approval attempt rejected
    unauth = client.post(
        f"/api/v1/agents/runs/{run_id}/review",
        headers=patient_headers,
        json={"approved": True, "feedback": "attempt"},
    )
    assert unauth.status_code in (401, 403)

    # Authorized approval
    approve = client.post(
        f"/api/v1/agents/runs/{run_id}/review",
        headers=admin_headers,
        json={"approved": True, "feedback": "Verified against staging chart."},
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["approval_status"] == "approved"
    assert approve.json()["status"] == "completed"

    # Duplicate approval handled safely
    dup = client.post(
        f"/api/v1/agents/runs/{run_id}/review",
        headers=admin_headers,
        json={"approved": True, "feedback": "duplicate"},
    )
    assert dup.status_code in (400, 409)

    # Rejection flow on a second run
    start2 = client.post(
        "/api/v1/agents/runs",
        headers=admin_headers,
        json={"patient_id": sample_patient.id, "query": "Verify allergy discrepancy."},
    )
    assert start2.status_code in (200, 201, 202)
    run2_id = start2.json()["run_id"]
    reject = client.post(
        f"/api/v1/agents/runs/{run2_id}/review",
        headers=admin_headers,
        json={"approved": False, "feedback": "Needs manual clinician reconciliation."},
    )
    assert reject.status_code == 200
    assert reject.json()["approval_status"] == "rejected"
    assert reject.json()["status"] == "rejected"

    # Verify audit records exist
    audit_rows = db.query(AuditLog).filter(AuditLog.resource_id.in_([run_id, run2_id])).all()
    assert len(audit_rows) >= 2


def test_staging_expired_jwt_rejected(client: TestClient, db: Session) -> None:
    """Expired access tokens must be rejected with HTTP 401."""
    admin_user = get_user_by_email(db, "admin@patient360.org")
    assert admin_user is not None
    expired = jwt.encode(
        {
            "sub": admin_user.id,
            "role": admin_user.role,
            "type": "access",
            "exp": int((datetime.now(UTC) - timedelta(minutes=5)).timestamp()),
        },
        settings.jwt_signing_secret,
        algorithm=settings.ALGORITHM,
    )
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401
