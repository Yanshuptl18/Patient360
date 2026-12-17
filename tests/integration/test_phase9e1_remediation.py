"""Phase 9E.1 targeted remediation regression tests.

Covers:
- F-01: vector search must always be patient-scoped and authorized.
- F-02: the Vercel frontend configuration must set security headers.
- F-03: every seeded demo document must have a curated, restorable PDF.
- F-04: the production Compose file must not ship usable default credentials.
- Document read authorization must fail closed when no user context is supplied.
"""

import hashlib
import json
import os
import re
import uuid
from datetime import date
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.api.v1 import vector as vector_module
from backend.auth.service import get_user_by_email
from backend.core.security import create_access_token
from backend.demo import restore as demo_restore
from backend.documents.service import get_document
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.patient import Patient, UserPatientPermission
from backend.vector.weaviate_store import get_weaviate_vector_store

LIVE_INFRA_ENABLED = os.environ.get("RUN_LIVE_INFRA_TESTS") == "1"


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------
def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _make_patient(db: Session) -> Patient:
    patient = Patient(
        mrn_synthetic=_unique("SYNTH-9E1"),
        first_name="Synthetic",
        last_name="Isolation",
        date_of_birth=date(1980, 1, 1),
        gender="other",
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient


def _make_vector_document(db: Session, patient_id: str, content: str) -> Document:
    document = Document(
        patient_id=patient_id,
        title=_unique("Synthetic vector document"),
        file_path=f"aa/{uuid.uuid4().hex}.pdf",
        file_hash_sha256=hashlib.sha256(content.encode()).hexdigest(),
        file_size_bytes=len(content),
        mime_type="application/pdf",
        doc_type="patient_record",
        ingestion_status="completed",
    )
    db.add(document)
    db.flush()
    chunk = DocumentChunk(
        document_id=document.id,
        chunk_index=0,
        page_number=1,
        content=content,
        raw_content=content,
        token_count=len(content.split()),
        metadata_json={
            "patient_id": patient_id,
            "doc_title": document.title,
            "doc_type": document.doc_type,
        },
    )
    db.add(chunk)
    db.commit()
    db.refresh(chunk)
    get_weaviate_vector_store().upsert_chunks([chunk])
    return document


def _grant_read(db: Session, email: str, patient_id: str) -> None:
    user = get_user_by_email(db, email)
    assert user is not None
    existing = (
        db.query(UserPatientPermission)
        .filter_by(user_id=user.id, patient_id=patient_id)
        .first()
    )
    if existing is None:
        db.add(
            UserPatientPermission(
                user_id=user.id, patient_id=patient_id, permission_level="read"
            )
        )
        db.commit()


def _headers(db: Session, email: str) -> dict[str, str]:
    user = get_user_by_email(db, email)
    assert user is not None
    token = create_access_token(subject=user.id, role=user.role)
    return {"Authorization": f"Bearer {token}"}


class _SearchSpy:
    """Records vector-store searches without touching Weaviate."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def search(self, **kwargs: object) -> list[object]:
        self.calls.append(kwargs)
        return []


# --------------------------------------------------------------------------------------
# F-01: API-level patient isolation
# --------------------------------------------------------------------------------------


@pytest.mark.skipif(not LIVE_INFRA_ENABLED, reason="Requires live Weaviate cluster")
def test_patient_can_only_search_authorized_vectors(
    client: TestClient, db: Session, patient_headers: dict[str, str]
) -> None:
    allowed = _make_patient(db)
    other = _make_patient(db)
    _make_vector_document(db, allowed.id, "synthetic shared token alpha record")
    _make_vector_document(db, other.id, "synthetic shared token beta record")
    _grant_read(db, "patient@patient360.org", allowed.id)

    response = client.post(
        "/api/v1/vector/search",
        json={"query": "synthetic shared token", "patient_id": allowed.id, "top_k": 10},
        headers=patient_headers,
    )

    assert response.status_code == 200, response.text
    results = response.json()
    assert results
    assert {item["patient_id"] for item in results} == {allowed.id}


def test_patient_cannot_search_another_patient(
    client: TestClient, db: Session, patient_headers: dict[str, str]
) -> None:
    allowed = _make_patient(db)
    other = _make_patient(db)
    _make_vector_document(db, allowed.id, "synthetic shared token alpha record")
    _make_vector_document(db, other.id, "synthetic shared token beta record")
    _grant_read(db, "patient@patient360.org", allowed.id)

    response = client.post(
        "/api/v1/vector/search",
        json={"query": "synthetic shared token", "patient_id": other.id},
        headers=patient_headers,
    )

    assert response.status_code == 403


def test_tampered_patient_id_is_denied(
    client: TestClient, db: Session, patient_headers: dict[str, str]
) -> None:
    allowed = _make_patient(db)
    _grant_read(db, "patient@patient360.org", allowed.id)

    response = client.post(
        "/api/v1/vector/search",
        json={"query": "synthetic", "patient_id": f"{allowed.id}-tampered"},
        headers=patient_headers,
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "synthetic"},
        {"query": "synthetic", "patient_id": None},
        {"query": "synthetic", "patient_id": ""},
    ],
)
def test_missing_null_or_empty_patient_id_is_rejected(
    client: TestClient,
    admin_headers: dict[str, str],
    payload: dict[str, object],
) -> None:
    response = client.post("/api/v1/vector/search", json=payload, headers=admin_headers)

    assert response.status_code == 422


def test_doctor_and_nurse_without_grant_are_denied(client: TestClient, db: Session) -> None:
    patient = _make_patient(db)
    _make_vector_document(db, patient.id, "synthetic shared token alpha record")

    for email in ("doctor@patient360.org", "nurse@patient360.org"):
        user = get_user_by_email(db, email)
        assert user is not None
        # Guarantee the premise: no grant for this fresh patient, regardless of test order.
        db.query(UserPatientPermission).filter_by(
            user_id=user.id, patient_id=patient.id
        ).delete(synchronize_session=False)
        db.commit()

        response = client.post(
            "/api/v1/vector/search",
            json={"query": "synthetic shared token", "patient_id": patient.id},
            headers=_headers(db, email),
        )
        assert response.status_code == 403, email


@pytest.mark.skipif(not LIVE_INFRA_ENABLED, reason="Requires live Weaviate cluster")
def test_hospital_admin_is_still_scoped_to_the_requested_patient(
    client: TestClient, db: Session
) -> None:
    first = _make_patient(db)
    second = _make_patient(db)
    _make_vector_document(db, first.id, "synthetic shared token alpha record")
    _make_vector_document(db, second.id, "synthetic shared token beta record")

    response = client.post(
        "/api/v1/vector/search",
        json={"query": "synthetic shared token", "patient_id": first.id, "top_k": 10},
        headers=_headers(db, "hospital_admin@patient360.org"),
    )

    assert response.status_code == 200, response.text
    assert {item["patient_id"] for item in response.json()} == {first.id}


def test_no_weaviate_search_runs_after_failed_authorization(
    client: TestClient, db: Session, patient_headers: dict[str, str], monkeypatch
) -> None:
    other = _make_patient(db)
    spy = _SearchSpy()
    monkeypatch.setattr(vector_module, "get_weaviate_vector_store", lambda: spy)

    response = client.post(
        "/api/v1/vector/search",
        json={"query": "synthetic", "patient_id": other.id},
        headers=patient_headers,
    )

    assert response.status_code == 403
    assert spy.calls == []


def test_direct_service_invocation_cannot_search_unfiltered() -> None:
    store = get_weaviate_vector_store()

    with pytest.raises(ValueError):
        store.search("synthetic", patient_id=None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        store.search("synthetic", patient_id="")
    with pytest.raises(ValueError):
        store.search("synthetic", patient_id="   ")


# --------------------------------------------------------------------------------------
# Fail-closed document read authorization
# --------------------------------------------------------------------------------------
def test_document_read_without_user_fails_closed(db: Session) -> None:
    patient = _make_patient(db)
    document = _make_vector_document(db, patient.id, "synthetic document content")

    with pytest.raises(Exception) as exc_info:
        get_document(db, document_id=document.id, current_user=None)

    assert exc_info.type.__name__ == "AuthorizationError"


# --------------------------------------------------------------------------------------
# F-02: Vercel security headers
# --------------------------------------------------------------------------------------
def test_vercel_config_sets_security_headers() -> None:
    config = json.loads(Path("frontend/vercel.json").read_text(encoding="utf-8"))
    headers = {
        header["key"].lower(): header["value"]
        for block in config["headers"]
        for header in block["headers"]
    }

    csp = headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert headers["strict-transport-security"].startswith("max-age=31536000")


# --------------------------------------------------------------------------------------
# F-03: every seeded demo document is curated and restorable
# --------------------------------------------------------------------------------------
def test_every_seeded_demo_document_has_a_curated_pdf() -> None:
    seeder_source = Path("scripts/seed_demo_data.py").read_text(encoding="utf-8")
    docs_block = seeder_source.split("docs_spec: list", 1)[1].split("created_docs_map", 1)[0]
    seeded_titles = re.findall(r'"title": "([^"]+)"', docs_block)

    curated_titles = [entry.title for entry in demo_restore.DEMO_DOCUMENTS]

    assert len(curated_titles) == len(set(curated_titles))
    assert sorted(seeded_titles) == sorted(curated_titles), (
        "Every seeded demo document must have a curated restorable PDF"
    )


def test_every_curated_demo_pdf_is_valid_and_synthetic() -> None:
    import pymupdf

    for entry in demo_restore.DEMO_DOCUMENTS:
        path = demo_restore.curated_pdf_path(entry)
        assert path.exists(), entry.filename
        content = path.read_bytes()
        assert content.startswith(b"%PDF-"), entry.filename
        document = pymupdf.open(path)
        try:
            text = "".join(page.get_text() for page in document)
        finally:
            document.close()
        assert "SYNTHETIC" in text.upper(), entry.filename
        assert demo_restore.curated_pdf_sha256(entry) == hashlib.sha256(content).hexdigest()


# --------------------------------------------------------------------------------------
# F-04: no weak production Compose defaults
# --------------------------------------------------------------------------------------
def test_prod_compose_requires_secrets_without_weak_defaults() -> None:
    path = Path("deployment/docker-compose.prod.yml")
    text = path.read_text(encoding="utf-8")
    yaml.safe_load(text)  # must remain valid YAML

    assert "patient360_production_password" not in text
    assert "change_me_weaviate_api_key" not in text
    for variable in ("POSTGRES_PASSWORD", "WEAVIATE_API_KEY", "SECRET_KEY", "GEMINI_API_KEY"):
        assert f"${{{variable}:?" in text, variable
