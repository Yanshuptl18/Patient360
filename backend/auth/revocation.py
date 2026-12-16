"""Server-side JWT revocation backed by the primary relational database.

This avoids the fragility of an in-memory denylist: revoked identifiers are durable and shared
by every worker that connects to the same database. Expired rows are retained only until the
token's natural expiry so the table does not grow without bound.

Tokens issued at login share a ``sid`` (session identifier) claim. Revoking a token also revokes
its session, so a refresh that races a logout cannot mint a usable access token: the replacement
carries the same ``sid`` and is rejected on first use.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.core.config import settings
from backend.core.exceptions import Patient360Exception
from backend.models.token_revocation import TokenRevocation

logger = logging.getLogger(__name__)


def _record_revocation(
    db: Session,
    *,
    jti: str,
    subject: str,
    token_type: str,
    expires_at: datetime,
) -> bool:
    """Persists a single revocation row, tolerating duplicate inserts.

    Raises a controlled 503 (rather than a generic 500 or a silent success) when the database
    cannot durably record the revocation, so callers never report a logout that was not stored.
    """
    db.add(
        TokenRevocation(
            jti=jti,
            subject=subject,
            token_type=token_type,
            revoked_at=datetime.now(UTC),
            expires_at=expires_at,
        )
    )
    try:
        db.commit()
        return True
    except IntegrityError:
        # Concurrent/duplicate revocation: the row already exists, which is the desired state.
        db.rollback()
        return False
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Could not persist token revocation: %s", type(exc).__name__)
        raise Patient360Exception(
            message=(
                "Session revocation could not be recorded because the authentication database is "
                "unavailable. The session has not been confirmed as logged out; please retry."
            ),
            code="REVOCATION_UNAVAILABLE",
            status_code=503,
        ) from exc


def _session_expiry(now: datetime) -> datetime:
    """Returns a conservative upper bound covering any token minted under the session."""
    return now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)


def revoke_jti(
    db: Session,
    *,
    jti: str,
    subject: str,
    token_type: str,
    expires_at: datetime,
) -> bool:
    """
    Revokes a single token identifier without touching its session/family.

    Used during refresh-token rotation: the old refresh token's ``jti`` is revoked while the
    shared ``sid`` (family) remains valid so the newly issued tokens can use it.
    """
    if not jti:
        return False

    now = datetime.now(UTC)
    if expires_at <= now:
        return False

    return _record_revocation(
        db,
        jti=jti,
        subject=subject,
        token_type=token_type,
        expires_at=expires_at,
    )


def is_family_revoked(db: Session, family_id: str | None) -> bool:
    """Returns True when the session/family identifier has been revoked (logout or token reuse)."""
    if not family_id:
        return False
    return is_token_revoked(db, family_id)


def revoke_family(db: Session, family_id: str, subject: str) -> bool:
    """
    Revokes an entire token family (all access and refresh tokens sharing a ``sid``).

    Called when refresh-token reuse is detected: a compromised refresh token must invalidate
    every token issued under the same session.
    """
    now = datetime.now(UTC)
    return _record_revocation(
        db,
        jti=family_id,
        subject=subject,
        token_type="family",
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )


def revoke_token_payload(db: Session, payload: dict[str, Any]) -> bool:
    """
    Records the token identifier as revoked and revokes its shared session.

    Returns ``True`` when a durable revocation row was written for the token, ``False`` when the
    token has no ``jti`` (legacy token), is already expired, or was already revoked.
    """
    jti = payload.get("jti")
    if not jti:
        return False

    now = datetime.now(UTC)
    raw_expiry = payload.get("exp")
    if isinstance(raw_expiry, (int, float)):
        expires_at = datetime.fromtimestamp(raw_expiry, tz=UTC)
    else:
        expires_at = now + timedelta(days=1)

    if expires_at <= now:
        # An expired token is already unusable; there is nothing to revoke.
        return False

    subject = str(payload.get("sub", ""))
    token_revoked = _record_revocation(
        db,
        jti=str(jti),
        subject=subject,
        token_type=str(payload.get("type", "access")),
        expires_at=expires_at,
    )

    session_id = payload.get("sid")
    if session_id:
        _record_revocation(
            db,
            jti=str(session_id),
            subject=subject,
            token_type="session",
            expires_at=_session_expiry(now),
        )

    return token_revoked


def is_token_revoked(db: Session, jti: str | None) -> bool:
    """Returns True when the given token identifier has an active revocation record."""
    if not jti:
        return False
    return db.query(TokenRevocation.jti).filter(TokenRevocation.jti == str(jti)).first() is not None


def is_session_revoked(db: Session, session_id: str | None) -> bool:
    """Returns True when the session that issued a token has been revoked by logout."""
    if not session_id:
        return False
    return is_token_revoked(db, session_id)


def is_token_or_session_revoked(db: Session, payload: dict[str, Any]) -> bool:
    """Returns True when either the token ``jti`` or its shared ``sid`` has been revoked."""
    return is_token_revoked(db, payload.get("jti")) or is_session_revoked(db, payload.get("sid"))


def purge_expired_revocations(db: Session) -> int:
    """Deletes revocation rows whose token has naturally expired. Returns the number removed."""
    deleted = (
        db.query(TokenRevocation)
        .filter(TokenRevocation.expires_at <= datetime.now(UTC))
        .delete(synchronize_session=False)
    )
    if deleted:
        db.commit()
    return int(deleted)
