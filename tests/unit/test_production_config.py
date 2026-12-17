"""Unit tests verifying production deployment assets, Dockerfiles, and Nginx reverse proxy configuration."""

from pathlib import Path

import pytest

from backend.core.config import Settings
from backend.core.secrets import generate_secure_secret_key


def test_backend_dockerfile_structure() -> None:
    """Verifies backend Dockerfile enforces multi-stage build, unprivileged user, and healthcheck."""
    df_path = Path("deployment/docker/backend.Dockerfile")
    assert df_path.exists(), "backend.Dockerfile missing"
    content = df_path.read_text(encoding="utf-8")

    assert "AS builder" in content
    assert "AS runner" in content
    assert "useradd" in content
    assert "USER appuser" in content
    assert "HEALTHCHECK" in content
    assert "uvicorn" in content


def test_frontend_dockerfile_structure() -> None:
    """Verifies frontend Dockerfile compiles via Node.js and serves via hardened Nginx."""
    df_path = Path("deployment/docker/frontend.Dockerfile")
    assert df_path.exists(), "frontend.Dockerfile missing"
    content = df_path.read_text(encoding="utf-8")

    assert "AS builder" in content
    assert "node:20-alpine" in content
    assert "nginx:1.27-alpine" in content
    assert "npm run build" in content
    assert "HEALTHCHECK" in content


def test_nginx_conf_security_and_proxy_rules() -> None:
    """Verifies Nginx configuration includes security headers, gzip, and proxy directives."""
    conf_path = Path("deployment/nginx/nginx.conf")
    assert conf_path.exists(), "nginx.conf missing"
    content = conf_path.read_text(encoding="utf-8")

    assert "gzip on;" in content
    assert "X-Frame-Options \"DENY\"" in content
    assert "X-Content-Type-Options \"nosniff\"" in content
    assert "proxy_pass http://backend_upstream;" in content
    assert "location /metrics" in content
    assert "try_files $uri $uri/ /index.html;" in content


def test_docker_compose_prod_specification() -> None:
    """Verifies production docker-compose defines resource constraints and isolated services."""
    compose_path = Path("deployment/docker-compose.prod.yml")
    assert compose_path.exists(), "docker-compose.prod.yml missing"
    content = compose_path.read_text(encoding="utf-8")

    # Check services
    assert "postgres:" in content
    assert "backend:" in content
    assert "frontend:" in content

    # No Qdrant service in production (Weaviate Cloud is managed)
    assert "qdrant" not in content.lower()

    # Backend uses Weaviate env vars
    assert "WEAVIATE_URL" in content
    assert "WEAVIATE_API_KEY" in content

    # Check resource limits
    assert "memory: 512M" in content
    assert "memory: 256M" in content

    # Check restart policy
    assert "restart: unless-stopped" in content


def test_ci_workflow_specification() -> None:
    """Verifies GitHub Actions CI workflow defines all required verification jobs."""
    ci_path = Path(".github/workflows/ci.yml")
    assert ci_path.exists(), "ci.yml missing"
    content = ci_path.read_text(encoding="utf-8")

    assert "backend-lint-and-typecheck:" in content
    assert "backend-test-suite:" in content
    assert "frontend-build:" in content
    assert "deployment-config-validation:" in content
    assert "ruff check ." in content
    assert "mypy backend" in content
    assert "pytest" in content
    assert "npm run build" in content


def test_production_storage_persistent_requires_var_data_path() -> None:
    """Production mode with STORAGE_MODE=persistent requires an absolute /var/data/ path."""
    with pytest.raises(ValueError, match="attached Render persistent disk"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="postgresql+psycopg2://user:pass@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_MODE="persistent",
            STORAGE_LOCAL_PATH="./storage/documents",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


def test_production_storage_ephemeral_accepts_tmp_path() -> None:
    """Production mode with STORAGE_MODE=ephemeral accepts /tmp/patient360_documents."""
    s = Settings(
        ENVIRONMENT="production",
        SECRET_KEY=generate_secure_secret_key(32),
        DEBUG=False,
        DEMO_MODE=False,
        DATABASE_URL="postgresql+psycopg2://user:pass@db.example:5432/patient360?sslmode=require",
        WEAVIATE_URL="https://weaviate.example",
        WEAVIATE_API_KEY="weaviate-test-key",
        CORS_ORIGINS=["https://patient360.example"],
        STORAGE_MODE="ephemeral",
        STORAGE_LOCAL_PATH="/tmp/patient360_documents",
        EPHEMERAL_STORAGE_ACKNOWLEDGED=True,
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="valid_mock_api_key_for_testing",
    )
    assert s.STORAGE_MODE == "ephemeral"
    assert s.STORAGE_LOCAL_PATH == "/tmp/patient360_documents"


def test_production_storage_ephemeral_requires_acknowledgement() -> None:
    """Production mode with STORAGE_MODE=ephemeral requires EPHEMERAL_STORAGE_ACKNOWLEDGED=True."""
    with pytest.raises(ValueError, match="STORAGE_MODE=ephemeral requires EPHEMERAL_STORAGE_ACKNOWLEDGED=True"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="postgresql+psycopg2://user:pass@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_MODE="ephemeral",
            STORAGE_LOCAL_PATH="/tmp/patient360_documents",
            EPHEMERAL_STORAGE_ACKNOWLEDGED=False,
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


def test_production_storage_ephemeral_rejects_unsafe_path() -> None:
    """Production mode with STORAGE_MODE=ephemeral rejects path traversal."""
    with pytest.raises(ValueError, match="Ephemeral production STORAGE_LOCAL_PATH must be a safe non-root absolute directory"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="postgresql+psycopg2://user:pass@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_MODE="ephemeral",
            STORAGE_LOCAL_PATH="/tmp/../../etc/passwd",
            EPHEMERAL_STORAGE_ACKNOWLEDGED=True,
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


def test_production_storage_unknown_mode_rejected() -> None:
    """Production mode with an unknown STORAGE_MODE value is rejected by pydantic validation."""
    with pytest.raises(ValueError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY=generate_secure_secret_key(32),
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="postgresql+psycopg2://user:pass@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://patient360.example"],
            STORAGE_MODE="invalid_mode",
            STORAGE_LOCAL_PATH="/tmp/patient360_documents",
            EPHEMERAL_STORAGE_ACKNOWLEDGED=True,
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="valid_mock_api_key_for_testing",
        )


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        ("https://patient360-omega.vercel.app", ["https://patient360-omega.vercel.app"]),
        (
            "https://patient360-omega.vercel.app, https://staging.patient360.example",
            ["https://patient360-omega.vercel.app", "https://staging.patient360.example"],
        ),
        (
            '["https://patient360-omega.vercel.app"]',
            ["https://patient360-omega.vercel.app"],
        ),
    ],
)
def test_cors_origins_env_parses_plain_csv_and_json(
    monkeypatch: pytest.MonkeyPatch, raw_value: str, expected: list[str]
) -> None:
    """Render dashboard plain/CSV/JSON CORS_ORIGINS values must all parse without SettingsError."""
    monkeypatch.setenv("CORS_ORIGINS", raw_value)
    s = Settings(_env_file=None)
    assert s.CORS_ORIGINS == expected
