"""Phase 1 security regression tests for OTP, RBAC, demo endpoints, and JWT secret handling."""

import time
from collections.abc import Iterator

import jwt
import pytest
from fastapi.testclient import TestClient

from backend.api.v1 import auth as auth_routes
from backend.core.config import Settings, settings
from backend.core.exceptions import AuthenticationError
from backend.core.security import create_access_token, create_refresh_token, decode_token


@pytest.fixture(autouse=True)
def clear_otp_state() -> Iterator[None]:
    """Ensure OTP registry and rate-limit state are isolated per test."""
    auth_routes.OTP_REGISTRY.clear()
    auth_routes.OTP_RATE_LIMITS.clear()
    yield
    auth_routes.OTP_REGISTRY.clear()
    auth_routes.OTP_RATE_LIMITS.clear()


def test_otp_never_exposes_code_in_production(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OTP endpoint must be disabled in production (503) and never leak dev_otp when DEBUG=False."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "EXPOSE_DEV_OTP", False)

    resp = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "clinician.prod@patient360.org", "role": "reviewer"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "OTP_UNAVAILABLE"

    # Even in non-production when DEBUG=False and EXPOSE_DEV_OTP=False, dev_otp must be None
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    resp_dev = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "clinician.dev@patient360.org", "role": "reviewer"},
    )
    assert resp_dev.status_code == 200
    assert resp_dev.json()["dev_otp"] is None


def test_otp_expiry_invalid_attempts_and_reuse_prevention(client: TestClient) -> None:
    """Verifies OTP expiry, 5-attempt lockout, and single-use consumption."""
    email = "otp.lifecycle@patient360.org"
    req_resp = client.post(
        "/api/v1/auth/otp/request",
        json={"email": email, "full_name": "Dr. Lifecycle", "role": "reviewer"},
    )
    assert req_resp.status_code == 200
    code = req_resp.json()["dev_otp"]
    assert code is not None

    # 5 invalid attempts should exhaust and invalidate the OTP session
    for _ in range(5):
        bad_resp = client.post(
            "/api/v1/auth/otp/verify",
            json={"email": email, "otp": "000000", "role": "reviewer"},
        )
        assert bad_resp.status_code == 401

    assert email not in auth_routes.OTP_REGISTRY

    # Request a fresh OTP, expire it manually, and verify it is rejected
    req_resp2 = client.post(
        "/api/v1/auth/otp/request",
        json={"email": email, "full_name": "Dr. Lifecycle", "role": "reviewer"},
    )
    code2 = req_resp2.json()["dev_otp"]
    auth_routes.OTP_REGISTRY[email]["expires_at"] = time.time() - 1.0
    expired_resp = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": email, "otp": code2, "role": "reviewer"},
    )
    assert expired_resp.status_code == 401
    assert "expired" in expired_resp.json()["error"]["message"].lower()

    # Request a third OTP, verify successfully, then confirm reuse fails
    req_resp3 = client.post(
        "/api/v1/auth/otp/request",
        json={"email": email, "full_name": "Dr. Lifecycle", "role": "reviewer"},
    )
    code3 = req_resp3.json()["dev_otp"]
    ok_resp = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": email, "otp": code3, "role": "reviewer"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["user"]["role"] == "reviewer"

    reuse_resp = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": email, "otp": code3, "role": "reviewer"},
    )
    assert reuse_resp.status_code == 401


def test_otp_request_rate_limiting(client: TestClient) -> None:
    """Exceeding OTP request threshold within the window returns 429 RATE_LIMITED."""
    email = "ratelimit.user@patient360.org"
    for _ in range(auth_routes.OTP_RATE_LIMIT_MAX_REQUESTS):
        resp = client.post(
            "/api/v1/auth/otp/request",
            json={"email": email, "role": "reviewer"},
        )
        assert resp.status_code == 200

    blocked = client.post(
        "/api/v1/auth/otp/request",
        json={"email": email, "role": "reviewer"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"


@pytest.mark.parametrize("privileged_role", ["admin", "hospital_admin", "demo"])
def test_public_otp_registration_blocks_privileged_roles(
    client: TestClient, privileged_role: str
) -> None:
    """Public OTP registration must reject privileged roles at both request and verify."""
    email = f"attacker.{privileged_role}@example.org"
    req_resp = client.post(
        "/api/v1/auth/otp/request",
        json={"email": email, "full_name": "Attacker", "role": privileged_role},
    )
    assert req_resp.status_code == 403
    assert req_resp.json()["error"]["code"] == "FORBIDDEN"

    # Even if an OTP session was created for a normal role, verify cannot escalate role
    ok_req = client.post(
        "/api/v1/auth/otp/request",
        json={"email": email, "full_name": "Attacker", "role": "reviewer"},
    )
    code = ok_req.json()["dev_otp"]
    escalate_resp = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": email, "otp": code, "full_name": "Attacker", "role": privileged_role},
    )
    assert escalate_resp.status_code == 403
    assert escalate_resp.json()["error"]["code"] == "FORBIDDEN"


def test_privileged_endpoints_reject_non_admin_roles(
    client: TestClient,
    reviewer_headers: dict[str, str],
    researcher_headers: dict[str, str],
    patient_headers: dict[str, str],
) -> None:
    """Admin-only user provisioning and audit-log endpoints enforce backend RBAC."""
    new_user = {
        "email": "escalate.test@patient360.org",
        "full_name": "Escalation Attempt",
        "role": "admin",
        "password": "StrongPassword123!",
    }
    for headers in (reviewer_headers, researcher_headers, patient_headers):
        assert client.get("/api/v1/auth/users", headers=headers).status_code == 403
        assert client.post("/api/v1/auth/users", json=new_user, headers=headers).status_code == 403
        assert client.get("/api/v1/auth/audit-logs", headers=headers).status_code == 403


def test_demo_endpoints_disabled_in_production(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Demo seeding, demo-roles, and demo-login must be disabled in production."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DEMO_MODE", False)

    seed_resp = client.post("/api/v1/auth/seed-demo-users")
    assert seed_resp.status_code == 403

    roles_resp = client.get("/api/v1/auth/demo-roles")
    assert roles_resp.status_code == 200
    assert roles_resp.json()["demo_mode"] is False
    assert roles_resp.json()["roles"] == []

    login_resp = client.post("/api/v1/auth/demo-login", json={"role_key": "system_admin"})
    assert login_resp.status_code == 403


def test_jwt_uses_jwt_secret_key_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    """JWT signing and verification must consistently use JWT_SECRET_KEY when set."""
    custom_jwt_secret = "a_very_strong_random_jwt_secret_key_for_testing_123456"
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", custom_jwt_secret)

    access = create_access_token(subject="user-jwt-1", role="reviewer")
    refresh = create_refresh_token(subject="user-jwt-1", role="reviewer")

    assert decode_token(access, expected_type="access")["sub"] == "user-jwt-1"
    assert decode_token(refresh, expected_type="refresh")["sub"] == "user-jwt-1"

    # A token signed only with SECRET_KEY (not JWT_SECRET_KEY) must be rejected
    forged = jwt.encode(
        {"sub": "user-jwt-1", "role": "admin", "type": "access"},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    with pytest.raises(AuthenticationError):
        decode_token(forged, expected_type="access")


def test_production_settings_reject_expose_dev_otp_and_weak_secrets() -> None:
    """Settings production validator rejects EXPOSE_DEV_OTP=True and weak secrets."""
    with pytest.raises(ValueError, match="EXPOSE_DEV_OTP"):
        Settings(
            ENVIRONMENT="production",
            DEBUG=False,
            DEMO_MODE=False,
            EXPOSE_DEV_OTP=True,
            SECRET_KEY="x" * 40,
            DATABASE_URL="postgresql+psycopg2://u:p@localhost:5432/db",
            WEAVIATE_URL="https://weaviate.example.cloud",
            WEAVIATE_API_KEY="weaviate-key",
            CORS_ORIGINS=["https://patient360.example.com"],
            STORAGE_MODE="ephemeral",
            STORAGE_LOCAL_PATH="/tmp/patient360_documents",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="gemini-key",
        )
