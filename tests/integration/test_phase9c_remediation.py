"""Phase 9C regression tests.

Covers the demo-first product decisions and the remediated Phase 9B findings:
- five fixed demo personas (no OTP), password login blocked for demo identities
- research API patient isolation
- hospital-admin privilege escalation
- unlinked document authorization scope
- audit-log role handling
- security headers and ephemeral-storage readiness
"""

import uuid
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.api.v1 import health as health_module
from backend.auth.service import DEMO_PERSONAS, create_user
from backend.core.config import settings
from backend.core.security import create_access_token
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.models.patient import Patient, UserPatientPermission
from backend.models.research import ResearchStudy
from backend.models.user import User
from backend.schemas.auth import RoleEnum, UserCreate


def _make_user(db: Session, role: str = "reviewer") -> User:
    email = f"phase9c-{role}-{uuid.uuid4().hex[:10]}@example.org"
    return create_user(
        db,
        UserCreate(
            email=email,
            full_name=f"Phase 9C {role}",
            role=RoleEnum(role),
            password="SyntheticPassw0rd!",
        ),
    )


def _headers(user: User) -> dict[str, str]:
    token = create_access_token(subject=user.id, role=user.role)
    return {"Authorization": f"Bearer {token}"}


def _make_patient(db: Session) -> Patient:
    patient = Patient(
        mrn_synthetic=f"SYNTH-9C-{uuid.uuid4().hex[:8]}",
        first_name="Synthetic",
        last_name="Patient",
        date_of_birth=date(1980, 1, 1),
        gender="other",
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient


def _grant(db: Session, user: User, patient: Patient, level: str = "read") -> None:
    db.add(
        UserPatientPermission(
            user_id=user.id, patient_id=patient.id, permission_level=level
        )
    )
    db.commit()


def _make_document(
    db: Session,
    patient_id: str | None,
    doc_type: str = "patient_record",
    with_chunk: bool = False,
) -> Document:
    doc = Document(
        patient_id=patient_id,
        title=f"Synthetic {doc_type} {uuid.uuid4().hex[:8]}",
        file_path=f"aa/{uuid.uuid4().hex}.pdf",
        file_hash_sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        file_size_bytes=128,
        mime_type="application/pdf",
        doc_type=doc_type,
        ingestion_status="completed",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    if with_chunk:
        db.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_index=0,
                page_number=1,
                content="Methods: randomized controlled trial of 222 patients. DOI: 10.1000/synthetic.",
                raw_content="Methods: randomized controlled trial of 222 patients.",
                token_count=12,
                metadata_json={"doc_title": doc.title},
            )
        )
        db.commit()
    return doc


def _make_study(db: Session, document: Document) -> ResearchStudy:
    study = ResearchStudy(document_id=document.id, title=f"Study {uuid.uuid4().hex[:8]}")
    db.add(study)
    db.commit()
    db.refresh(study)
    return study


# ---------------------------------------------------------------------------
# Demo-first authentication
# ---------------------------------------------------------------------------


def test_all_five_demo_personas_can_log_in(client: TestClient) -> None:
    """Every predefined persona issues a normal JWT for its fixed role."""
    for role_key, info in DEMO_PERSONAS.items():
        response = client.post("/api/v1/auth/demo-login", json={"role_key": role_key})
        assert response.status_code == 200, role_key
        payload = response.json()
        assert payload["access_token"]
        assert payload["refresh_token"]
        assert payload["user"]["email"] == info["email"]
        assert payload["user"]["role"] == info["role"]


def test_unknown_demo_identity_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/auth/demo-login", json={"role_key": "root_override"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_DEMO_ROLE"


def test_demo_login_cannot_escalate_role_from_request_body(client: TestClient) -> None:
    """Client-supplied role/user fields are ignored; the persona mapping is authoritative."""
    response = client.post(
        "/api/v1/auth/demo-login",
        json={"role_key": "patient", "role": "admin", "email": "admin@patient360.org"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["user"]["role"] == "patient"
    assert payload["user"]["email"] == DEMO_PERSONAS["patient"]["email"]


def test_demo_persona_cannot_password_login(client: TestClient) -> None:
    """A known/shared demo credential must not authenticate a persona through /auth/login."""
    # Ensure the persona exists first.
    assert client.post("/api/v1/auth/demo-login", json={"role_key": "system_admin"}).status_code == 200
    response = client.post(
        "/api/v1/auth/login",
        json={"email": DEMO_PERSONAS["system_admin"]["email"], "password": "Patient360Secure!"},
    )
    assert response.status_code == 401


def test_demo_login_token_is_revoked_by_logout(client: TestClient) -> None:
    login = client.post("/api/v1/auth/demo-login", json={"role_key": "doctor"})
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers, json={}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_demo_login_is_rate_limited(client: TestClient, monkeypatch) -> None:
    from backend.core.rate_limit import rate_limiter

    rate_limiter.reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "LOGIN_RATE_LIMIT_MAX_REQUESTS", 1)
    monkeypatch.setattr(settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 60)
    try:
        first = client.post("/api/v1/auth/demo-login", json={"role_key": "nurse"})
        second = client.post("/api/v1/auth/demo-login", json={"role_key": "nurse"})
        assert first.status_code == 200
        assert second.status_code == 429
    finally:
        rate_limiter.reset()


def test_public_demo_disables_destructive_patient_deletion(
    client: TestClient, db: Session, admin_headers: dict[str, str], monkeypatch
) -> None:
    patient = _make_patient(db)
    monkeypatch.setattr(settings, "DEMO_ACCOUNTS_ENABLED", True)
    response = client.delete(f"/api/v1/patients/{patient.id}", headers=admin_headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_demo_accounts_flag_is_independent_of_demo_mode(monkeypatch) -> None:
    from backend.auth.service import demo_accounts_enabled

    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "DEMO_ACCOUNTS_ENABLED", True)
    assert demo_accounts_enabled() is True
    monkeypatch.setattr(settings, "DEMO_ACCOUNTS_ENABLED", False)
    assert demo_accounts_enabled() is False


# ---------------------------------------------------------------------------
# Research patient isolation (Phase 9B H-1)
# ---------------------------------------------------------------------------


def test_research_endpoints_enforce_patient_isolation(
    client: TestClient, db: Session
) -> None:
    user_a = _make_user(db, "reviewer")
    patient_a = _make_patient(db)
    patient_b = _make_patient(db)
    _grant(db, user_a, patient_a, "write")

    doc_a = _make_document(db, patient_a.id, with_chunk=True)
    doc_b = _make_document(db, patient_b.id, with_chunk=True)
    doc_b_unstudied = _make_document(db, patient_b.id, with_chunk=True)
    study_a = _make_study(db, doc_a)
    study_b = _make_study(db, doc_b)
    headers_a = _headers(user_a)

    # 1. Listing only contains authorized studies.
    listing = client.get("/api/v1/research/studies", headers=headers_a)
    assert listing.status_code == 200
    listed_ids = {item["id"] for item in listing.json()}
    assert study_a.id in listed_ids
    assert study_b.id not in listed_ids

    # 2. Direct retrieval of another dossier's study is indistinguishable from missing.
    assert (
        client.get(f"/api/v1/research/studies/{study_b.id}", headers=headers_a).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/research/studies/{study_a.id}", headers=headers_a).status_code
        == 200
    )

    # 3. Mixed-authority comparison is rejected as a whole.
    compare = client.post(
        "/api/v1/research/compare",
        headers=headers_a,
        json={"study_ids": [study_a.id, study_b.id], "comparison_topic": "Synthetic"},
    )
    assert compare.status_code == 404

    # 4. Export of another dossier's study is rejected.
    export = client.post(
        "/api/v1/research/export",
        headers=headers_a,
        json={"study_ids": [study_b.id], "comparison_topic": "Synthetic"},
    )
    assert export.status_code == 404

    # 5. Extraction from another dossier's document is rejected and creates no study.
    extract = client.post(f"/api/v1/research/extract/{doc_b_unstudied.id}", headers=headers_a)
    assert extract.status_code == 403
    assert (
        db.query(ResearchStudy)
        .filter(ResearchStudy.document_id == doc_b_unstudied.id)
        .count()
        == 0
    )

    # 6. Authorized functionality still works.
    assert (
        client.post(f"/api/v1/research/extract/{doc_a.id}", headers=headers_a).status_code
        == 200
    )
    authorized_compare = client.post(
        "/api/v1/research/compare",
        headers=headers_a,
        json={"study_ids": [study_a.id], "comparison_topic": "Synthetic"},
    )
    assert authorized_compare.status_code == 200


def test_research_library_literature_remains_visible(client: TestClient, db: Session) -> None:
    """Non-patient research literature stays readable without granting patient access."""
    user = _make_user(db, "researcher")
    library_doc = _make_document(db, None, doc_type="research_paper")
    library_study = _make_study(db, library_doc)

    listing = client.get("/api/v1/research/studies", headers=_headers(user))
    assert listing.status_code == 200
    assert library_study.id in {item["id"] for item in listing.json()}
    assert (
        client.get(
            f"/api/v1/research/studies/{library_study.id}", headers=_headers(user)
        ).status_code
        == 200
    )


# ---------------------------------------------------------------------------
# Privilege escalation (Phase 9B)
# ---------------------------------------------------------------------------


def test_hospital_admin_cannot_provision_admin_accounts(
    client: TestClient, db: Session
) -> None:
    hospital_admin = _make_user(db, "hospital_admin")
    headers = _headers(hospital_admin)

    for privileged_role in ("admin", "hospital_admin"):
        response = client.post(
            "/api/v1/auth/users",
            headers=headers,
            json={
                "email": f"escalation-{uuid.uuid4().hex[:8]}@example.org",
                "full_name": "Escalation Attempt",
                "role": privileged_role,
                "password": "SyntheticPassw0rd!",
            },
        )
        assert response.status_code == 403, privileged_role

    # A hospital administrator may still provision ordinary clinical accounts.
    allowed = client.post(
        "/api/v1/auth/users",
        headers=headers,
        json={
            "email": f"normal-{uuid.uuid4().hex[:8]}@example.org",
            "full_name": "Normal Provisioning",
            "role": "reviewer",
            "password": "SyntheticPassw0rd!",
        },
    )
    assert allowed.status_code == 201


def test_system_admin_can_still_provision_admin_accounts(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/v1/auth/users",
        headers=admin_headers,
        json={
            "email": f"legit-admin-{uuid.uuid4().hex[:8]}@example.org",
            "full_name": "Legitimate Admin",
            "role": "admin",
            "password": "SyntheticPassw0rd!",
        },
    )
    assert response.status_code == 201
    assert response.json()["role"] == "admin"


# ---------------------------------------------------------------------------
# Unlinked document ownership (Phase 9B)
# ---------------------------------------------------------------------------


def test_unlinked_documents_are_not_globally_accessible(
    client: TestClient, db: Session, admin_headers: dict[str, str]
) -> None:
    regular_user = _make_user(db, "reviewer")
    headers = _headers(regular_user)

    system_doc = _make_document(db, None, doc_type="patient_record")
    for method, url in (
        ("get", f"/api/v1/documents/{system_doc.id}"),
        ("get", f"/api/v1/documents/{system_doc.id}/download"),
        ("delete", f"/api/v1/documents/{system_doc.id}"),
        ("post", f"/api/v1/documents/{system_doc.id}/ingest"),
    ):
        response = getattr(client, method)(url, headers=headers)
        assert response.status_code == 403, (method, url)

    # Administrators retain a clear system-owned scope.
    assert client.get(f"/api/v1/documents/{system_doc.id}", headers=admin_headers).status_code == 200


def test_unlinked_library_document_is_read_only_for_users(
    client: TestClient, db: Session, admin_headers: dict[str, str]
) -> None:
    regular_user = _make_user(db, "researcher")
    headers = _headers(regular_user)
    library_doc = _make_document(db, None, doc_type="research_paper")

    assert client.get(f"/api/v1/documents/{library_doc.id}", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/documents/{library_doc.id}", headers=headers).status_code == 403
    assert client.delete(f"/api/v1/documents/{library_doc.id}", headers=admin_headers).status_code == 200


def test_upload_without_patient_is_rejected(
    client: TestClient, reviewer_headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/v1/documents/upload",
        headers=reviewer_headers,
        files={"file": ("synthetic.pdf", b"%PDF-1.4\n% synthetic\n", "application/pdf")},
        data={"title": "Unlinked upload"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PATIENT_REQUIRED"


# ---------------------------------------------------------------------------
# Audit log authorization (Phase 9B)
# ---------------------------------------------------------------------------


def test_audit_log_roles(
    client: TestClient,
    db: Session,
    admin_headers: dict[str, str],
    reviewer_headers: dict[str, str],
) -> None:
    hospital_admin = _make_user(db, "hospital_admin")

    assert client.get("/api/v1/auth/audit-logs", headers=admin_headers).status_code == 200
    assert (
        client.get("/api/v1/auth/audit-logs", headers=_headers(hospital_admin)).status_code
        == 200
    )
    assert client.get("/api/v1/auth/audit-logs", headers=reviewer_headers).status_code == 403
    assert client.get("/api/v1/auth/audit-logs").status_code == 401


# ---------------------------------------------------------------------------
# Security headers and storage readiness
# ---------------------------------------------------------------------------


def test_security_headers_are_present(client: TestClient) -> None:
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "content-security-policy" in response.headers
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_ephemeral_storage_is_not_reported_ready_in_production(monkeypatch) -> None:
    monkeypatch.setattr(health_module.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(health_module.settings, "STORAGE_MODE", "ephemeral")
    monkeypatch.setattr(health_module.settings, "EPHEMERAL_STORAGE_ACKNOWLEDGED", False)
    is_healthy, _, message = health_module.check_storage_health()
    assert is_healthy is False
    assert "Ephemeral" in message
