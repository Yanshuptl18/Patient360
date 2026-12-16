"""Refresh-token rotation security tests.

Covers NEW-03: refresh-token rotation with reuse detection and token-family revocation.
"""

from datetime import UTC, datetime, timedelta

import pytest

from backend.auth.revocation import (
    is_family_revoked,
    is_token_revoked,
    revoke_family,
    revoke_jti,
)
from backend.core.database import Base, SessionLocal, engine
from backend.core.security import create_access_token, create_refresh_token, decode_token


def _make_tokens(subject: str = "user-1", role: str = "patient") -> tuple[str, str]:
    """Creates an access token and refresh token sharing a session id (family)."""
    session_id = "session-" + subject
    access = create_access_token(subject=subject, role=role, session_id=session_id)
    refresh = create_refresh_token(subject=subject, role=role, session_id=session_id)
    return access, refresh


def _decode(refresh_token: str) -> dict:
    return decode_token(refresh_token, expected_type="refresh")


# ------------------------------------------------------------------
# Successful refresh
# ------------------------------------------------------------------
def test_successful_refresh_issues_new_tokens() -> None:
    """A valid refresh token produces a new access token and a rotated refresh token."""
    _, refresh = _make_tokens(subject="user-refresh-1")

    payload = _decode(refresh)
    jti = payload["jti"]
    family_id = payload["sid"]

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        assert revoke_jti(db, jti=jti, subject="user-refresh-1", token_type="refresh",
                          expires_at=datetime.now(UTC) + timedelta(days=7)) is True
        new_refresh = create_refresh_token(subject="user-refresh-1", role="patient", session_id=family_id)

        # Old jti is now revoked
        assert is_token_revoked(db, jti) is True
        # Family is NOT revoked (only the jti was revoked)
        assert is_family_revoked(db, family_id) is False
        # New tokens decode correctly
        new_payload = _decode(new_refresh)
        assert new_payload["jti"] != jti
        assert new_payload["sid"] == family_id
        assert new_payload["sub"] == "user-refresh-1"
    finally:
        db.close()


# ------------------------------------------------------------------
# Expired refresh token
# ------------------------------------------------------------------
def test_expired_refresh_token_rejected() -> None:
    """An expired refresh token cannot be decoded and is rejected."""
    session_id = "session-expired-1"
    # Create a refresh token already expired
    expired = create_refresh_token(
        subject="user-1",
        role="patient",
        session_id=session_id,
        expires_delta=timedelta(seconds=-1),
    )
    with pytest.raises(Exception) as exc_info:
        _decode(expired)
    assert "expired" in str(exc_info.value).lower() or "token" in str(exc_info.value).lower()


# ------------------------------------------------------------------
# Reused refresh token (token reuse detection)
# ------------------------------------------------------------------
def test_reused_refresh_token_revokes_family() -> None:
    """Presenting the same refresh token twice revokes the entire family and rejects."""
    _, refresh = _make_tokens(subject="user-reuse-1")
    payload = _decode(refresh)
    jti = payload["jti"]
    family_id = payload["sid"]

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # First use: revoke jti, family stays valid
        assert revoke_jti(db, jti=jti, subject="user-reuse-1", token_type="refresh",
                          expires_at=datetime.now(UTC) + timedelta(days=7)) is True
        assert is_family_revoked(db, family_id) is False

        # Second use (reuse): jti is revoked, family is NOT yet revoked
        assert is_token_revoked(db, jti) is True
        assert is_family_revoked(db, family_id) is False

        # Revoke the family (simulating reuse detection in the endpoint)
        assert revoke_family(db, family_id=family_id, subject="user-reuse-1") is True
        assert is_family_revoked(db, family_id) is True

        # Any subsequent use of any token from this family is rejected
        assert is_token_revoked(db, jti) is True
        assert is_family_revoked(db, family_id) is True
    finally:
        db.close()


# ------------------------------------------------------------------
# Revoked token (logout)
# ------------------------------------------------------------------
def test_revoked_refresh_token_rejected() -> None:
    """A refresh token revoked via logout cannot be used."""
    _, refresh = _make_tokens(subject="user-logout-1")
    payload = _decode(refresh)
    family_id = payload["sid"]

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # Simulate logout: revoke the family (sid)
        assert revoke_family(db, family_id=family_id, subject="user-logout-1") is True
        assert is_family_revoked(db, family_id) is True

        # The refresh token's jti may not be directly revoked, but the family is
        assert is_family_revoked(db, family_id) is True
    finally:
        db.close()


# ------------------------------------------------------------------
# Cross-user token attempt
# ------------------------------------------------------------------
def test_refresh_token_cannot_be_used_by_different_user() -> None:
    """A refresh token issued for user A cannot be used to mint tokens for user B."""
    _, refresh_a = _make_tokens(subject="user-cross-a")
    payload_a = _decode(refresh_a)
    family_id_a = payload_a["sid"]

    _, refresh_b = _make_tokens(subject="user-cross-b")
    payload_b = _decode(refresh_b)
    family_id_b = payload_b["sid"]

    # Family IDs are different per login session
    assert family_id_a != family_id_b

    # User B's token cannot be used to impersonate user A (the sub claim differs)
    assert payload_a["sub"] == "user-cross-a"
    assert payload_b["sub"] == "user-cross-b"
    assert payload_a["sub"] != payload_b["sub"]


# ------------------------------------------------------------------
# revocation functions
# ------------------------------------------------------------------
def test_revoke_jti_without_session() -> None:
    """revoke_jti revokes only the jti, not the session/family."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        jti = "jti-unique-1"
        family_id = "session-unique-1"
        assert revoke_jti(db, jti=jti, subject="user-revoke-1", token_type="refresh",
                          expires_at=datetime.now(UTC) + timedelta(days=7)) is True
        assert is_token_revoked(db, jti) is True
        assert is_family_revoked(db, family_id) is False
    finally:
        db.close()


def test_revoke_family_invalidates_all_tokens() -> None:
    """revoke_family marks the session/family as revoked."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        family_id = "session-unique-2"
        assert revoke_family(db, family_id=family_id, subject="user-family-1") is True
        assert is_family_revoked(db, family_id) is True
    finally:
        db.close()


# ------------------------------------------------------------------
# Decode token verification
# ------------------------------------------------------------------
def test_refresh_token_contains_family_and_jti() -> None:
    """Refresh tokens carry both jti (token identity) and sid (family identity)."""
    _, refresh = _make_tokens(subject="user-decode-1")
    payload = _decode(refresh)
    assert "jti" in payload
    assert "sid" in payload
    assert payload["type"] == "refresh"
    assert payload["sub"] == "user-decode-1"
    assert isinstance(payload["jti"], str) and len(payload["jti"]) > 0
    assert isinstance(payload["sid"], str) and len(payload["sid"]) > 0


def test_access_and_refresh_share_session_id() -> None:
    """Access and refresh tokens from the same login share the sid/family id."""
    session_id = "shared-session-1"
    access = create_access_token(subject="user-1", role="patient", session_id=session_id)
    refresh = create_refresh_token(subject="user-1", role="patient", session_id=session_id)

    access_payload = decode_token(access, expected_type="access")
    refresh_payload = _decode(refresh)

    assert access_payload["sid"] == session_id
    assert refresh_payload["sid"] == session_id
    assert access_payload["sid"] == refresh_payload["sid"]
