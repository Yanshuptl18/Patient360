"""Unit tests for secret management and production safety validation."""

import pytest

from backend.core.config import Settings
from backend.core.secrets import generate_secure_secret_key, validate_secret_strength


def test_generate_secure_secret_key() -> None:
    key = generate_secure_secret_key(32)
    assert len(key) == 64
    assert isinstance(key, str)


def test_validate_secret_strength() -> None:
    # Weak keys
    assert validate_secret_strength("short")["valid"] is False
    assert validate_secret_strength("patient360_development_insecure_secret_key")["valid"] is False

    # Strong key
    strong = generate_secure_secret_key(32)
    result = validate_secret_strength(strong)
    assert result["valid"] is True
    assert result["length"] == 64


def test_production_settings_rejects_insecure_key() -> None:
    # Reject default key in production
    with pytest.raises(ValueError, match="Default development SECRET_KEY is strictly prohibited"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="patient360_development_insecure_secret_key_change_in_production_32chars",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )

    # Reject short key in production
    with pytest.raises(ValueError, match="must be at least 32 characters"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="too_short_key",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )

    # Accept valid strong key
    valid_key = generate_secure_secret_key(32)
    s = Settings(
        ENVIRONMENT="production",
        SECRET_KEY=valid_key,
        DEBUG=False,
        DEMO_MODE=False,
        DATABASE_URL="postgresql+psycopg2://user:password@db.example:5432/patient360?sslmode=require",
        WEAVIATE_URL="https://weaviate.example",
        WEAVIATE_API_KEY="weaviate-test-key",
        CORS_ORIGINS=["https://patient360.example"],
        STORAGE_LOCAL_PATH="/var/data/patient360",
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="valid_mock_api_key_for_testing",
    )
    assert s.SECRET_KEY == valid_key
    assert s.LLM_FALLBACK_TO_MOCK is False
    assert s.ALLOW_MOCK_IN_PRODUCTION is False


def test_production_settings_reject_sqlite_database() -> None:
    with pytest.raises(ValueError, match="DATABASE_URL must use the existing managed PostgreSQL"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="sqlite:///./patient360.db?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_LOCAL_PATH="/var/data/patient360",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


def test_production_settings_reject_demo_mode() -> None:
    with pytest.raises(ValueError, match="DEMO_MODE must be false"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=True,
            DATABASE_URL="postgresql+psycopg2://user:password@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_LOCAL_PATH="/var/data/patient360",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


def test_production_settings_reject_local_document_storage() -> None:
    with pytest.raises(ValueError, match="attached Render persistent disk"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="postgresql+psycopg2://user:password@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_MODE="persistent",
            STORAGE_LOCAL_PATH="./storage/documents",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


@pytest.mark.parametrize("storage_path", ["/var/data/../tmp/documents", "/var/data"])
def test_production_settings_reject_unsafe_persistent_paths(storage_path: str) -> None:
    with pytest.raises(ValueError, match="attached Render persistent disk"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="postgresql+psycopg2://user:password@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_MODE="persistent",
            STORAGE_LOCAL_PATH=storage_path,
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql+psycopg2://user:password@db.example:5432/patient360",
        "postgresql+psycopg2://user:password@db.example:5432/patient360?sslmode=disable",
        "postgresql+psycopg2://user:password@db.example:5432/patient360?sslmode=prefer",
    ],
)
def test_production_settings_require_sslmode(database_url: str) -> None:
    """Production requires sslmode=require in DATABASE_URL."""
    with pytest.raises(ValueError, match="sslmode=require"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL=database_url,
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_LOCAL_PATH="/var/data/patient360",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


def test_production_settings_accept_sslmode_require() -> None:
    """Production accepts DATABASE_URL with sslmode=require."""
    s = Settings(
        ENVIRONMENT="production",
        SECRET_KEY=generate_secure_secret_key(32),
        DEBUG=False,
        DEMO_MODE=False,
        DATABASE_URL="postgresql+psycopg2://user:password@db.example:5432/patient360?sslmode=require",
        WEAVIATE_URL="https://weaviate.example",
        WEAVIATE_API_KEY="weaviate-test-key",
        CORS_ORIGINS=["https://patient360.example"],
        STORAGE_LOCAL_PATH="/var/data/patient360",
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="valid_mock_api_key_for_testing",
    )
    assert "sslmode=require" in s.DATABASE_URL.lower()


def test_production_settings_require_weaviate_api_key() -> None:
    """Production requires WEAVIATE_API_KEY to be set."""
    from unittest.mock import patch

    from backend.core.config import settings
    from backend.core.exceptions import Patient360Exception
    from backend.vector.weaviate_store import WeaviateVectorStore

    with (
        patch.object(settings, "ENVIRONMENT", "production"),
        patch.object(settings, "WEAVIATE_API_KEY", ""),
    ):
        with pytest.raises(Patient360Exception, match="WEAVIATE_API_KEY is required in production mode"):
            WeaviateVectorStore()


@pytest.mark.parametrize(
    "origin",
    ["http://patient360.example", "https://*.vercel.app", "https://patient360.example/path", "https://127.0.0.1"],
)
def test_production_settings_reject_non_explicit_cors_origins(origin: str) -> None:
    with pytest.raises(ValueError, match="explicit HTTPS production frontend origins"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="postgresql+psycopg2://user:password@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=[origin],
            STORAGE_LOCAL_PATH="/var/data/patient360",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )
