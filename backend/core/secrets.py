"""Secret management and key rotation utilities for environment-based deployments."""

import logging
import os
import secrets
from typing import Any

logger = logging.getLogger(__name__)


def generate_secure_secret_key(num_bytes: int = 32) -> str:
    """Generates a cryptographically strong hex string suitable for JWT_SECRET_KEY."""
    return secrets.token_hex(num_bytes)


def get_secret(
    secret_id: str,
    default: str | None = None,
) -> str | None:
    """Read a secret from the process environment, falling back to a safe default."""
    val = os.environ.get(secret_id, default)
    return str(val) if val is not None else None


def validate_secret_strength(secret_value: str, min_length: int = 32) -> dict[str, Any]:
    """Validates entropy and length requirements for cryptographic secrets."""
    if not secret_value:
        return {"valid": False, "reason": "Secret cannot be empty."}

    if len(secret_value) < min_length:
        return {
            "valid": False,
            "reason": f"Secret length ({len(secret_value)}) is under required minimum {min_length}.",
        }

    weak_substrings = ["default", "secret", "insecure", "password", "test", "development"]
    if any(weak in secret_value.lower() for weak in weak_substrings):
        return {
            "valid": False,
            "reason": "Secret contains common insecure substrings.",
        }

    return {"valid": True, "length": len(secret_value), "entropy_bits": len(secret_value) * 4}
