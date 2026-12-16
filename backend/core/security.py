"""Cryptographic security utilities: password hashing and JWT token management."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from passlib.context import CryptContext

from backend.core.config import settings
from backend.core.exceptions import AuthenticationError

# Configure password hashing context with bcrypt
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plain password against the stored bcrypt hash."""
    return bool(pwd_context.verify(plain_password, hashed_password))


def get_password_hash(password: str) -> str:
    """Generates a secure bcrypt hash for a plaintext password."""
    return str(pwd_context.hash(password))


def create_access_token(
    subject: str,
    role: str,
    expires_delta: timedelta | None = None,
    session_id: str | None = None,
) -> str:
    """Creates a signed JWT access token bound to a server-side session identifier."""
    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode: dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "sid": session_id or str(uuid.uuid4()),
        "exp": int(expire.timestamp()),
        "iat": int(datetime.now(UTC).timestamp()),
    }
    return jwt.encode(to_encode, settings.jwt_signing_secret, algorithm=settings.ALGORITHM)


def create_refresh_token(
    subject: str,
    role: str,
    expires_delta: timedelta | None = None,
    session_id: str | None = None,
) -> str:
    """Creates a signed JWT refresh token bound to a server-side session identifier."""
    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    to_encode: dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "type": "refresh",
        "jti": str(uuid.uuid4()),
        "sid": session_id or str(uuid.uuid4()),
        "exp": int(expire.timestamp()),
        "iat": int(datetime.now(UTC).timestamp()),
    }
    return jwt.encode(to_encode, settings.jwt_signing_secret, algorithm=settings.ALGORITHM)


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    """
    Decodes and validates a JWT token.
    Raises AuthenticationError if expired, malformed, or of invalid type.
    """
    try:
        payload = jwt.decode(
            token,
            settings.jwt_signing_secret,
            algorithms=[settings.ALGORITHM],
        )
    except jwt.ExpiredSignatureError:
        raise AuthenticationError("Token has expired. Please re-authenticate.") from None
    except jwt.InvalidTokenError:
        # Do not echo the underlying decoder error; it can disclose implementation details.
        raise AuthenticationError("Invalid authentication token. Please sign in again.") from None

    if expected_type and payload.get("type") != expected_type:
        raise AuthenticationError(f"Invalid token type: expected {expected_type}")
    return payload
