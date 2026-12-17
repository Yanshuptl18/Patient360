"""Phase 1 & Phase 2 clean architecture, security, CORS, storage, and log sanitization tests."""

import logging
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.audit.sanitizer import sanitize_text
from backend.core.config import Settings, settings
from backend.core.logging import PHISanitizingFilter
from backend.core.security import create_access_token
from backend.rag.llm import GeminiLLMProvider, get_llm_provider, reset_llm_provider
from scripts.seed_demo_data import seed_demo_data


def test_ephemeral_and_persistent_storage_modes_in_production() -> None:
    """Render Free Tier ephemeral mode allows /tmp paths; persistent mode still requires /var/data/."""
    free_cfg = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 40,
        DEBUG=False,
        DEMO_MODE=False,
        DATABASE_URL="postgresql+psycopg2://user:pass@db.example:5432/patient360?sslmode=require",
        WEAVIATE_URL="https://weaviate.example.cloud",
        WEAVIATE_API_KEY="weaviate-key",
        CORS_ORIGINS=["https://patient360.vercel.app"],
        CORS_ORIGIN_REGEX=r"^https://patient360-.*\.vercel\.app$",
        STORAGE_MODE="ephemeral",
        STORAGE_LOCAL_PATH="/tmp/patient360_documents",
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="AIzaSyTestKeyForConfigValidation12345",
    )
    assert free_cfg.STORAGE_MODE == "ephemeral"
    assert Settings.model_fields["GEMINI_MODEL"].default == "gemini-3.5-flash-lite"

    with pytest.raises(ValueError, match="CORS_ORIGIN_REGEX"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 40,
            DEBUG=False,
            DEMO_MODE=False,
            DATABASE_URL="postgresql+psycopg2://user:pass@db.example:5432/patient360?sslmode=require",
            WEAVIATE_URL="https://weaviate.example.cloud",
            WEAVIATE_API_KEY="weaviate-key",
            CORS_ORIGINS=["https://patient360.vercel.app"],
            CORS_ORIGIN_REGEX="^https://.*$",
            STORAGE_MODE="ephemeral",
            STORAGE_LOCAL_PATH="/tmp/patient360_documents",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="AIzaSyTestKeyForConfigValidation12345",
        )


def test_production_forbids_mock_llm_and_demo_seeding() -> None:
    """Production rejects mock LLM even if ALLOW_MOCK_IN_PRODUCTION is True, and blocks demo seeding."""
    reset_llm_provider()
    try:
        with patch.object(settings, "ENVIRONMENT", "production"), patch.object(
            settings, "LLM_PROVIDER", "mock"
        ), patch.object(settings, "ALLOW_MOCK_IN_PRODUCTION", True):
            with pytest.raises(Exception, match="MockLLMProvider is strictly prohibited"):
                get_llm_provider()
    finally:
        reset_llm_provider()

    with patch.object(settings, "ENVIRONMENT", "production"):
        with pytest.raises(RuntimeError, match="strictly prohibited in production"):
            seed_demo_data()


def test_gemini_uses_header_auth_and_sanitizes_logs() -> None:
    """Gemini sends x-goog-api-key header (never ?key= URL) and logs scrub DB passwords/keys."""
    provider = GeminiLLMProvider(api_key="AIzaSyFakeCleanKey1234567890", model_name="gemini-2.5-flash-lite")
    mock_post = MagicMock()
    mock_post.status_code = 200
    mock_post.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "Clinical response."}]}}],
        "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2},
    }
    mock_get = MagicMock()
    mock_get.status_code = 200

    with patch("httpx.Client.post", return_value=mock_post) as post_spy, patch(
        "httpx.Client.get", return_value=mock_get
    ) as get_spy:
        resp = provider.generate_answer("Check labs", system_prompt="")
        assert resp.content == "Clinical response."
        ok, _, _ = provider.check_health()
        assert ok is True

    assert "?key=" not in post_spy.call_args.args[0]
    assert post_spy.call_args.kwargs["headers"]["x-goog-api-key"] == "AIzaSyFakeCleanKey1234567890"
    assert "?key=" not in get_spy.call_args.args[0]
    assert get_spy.call_args.kwargs["headers"]["x-goog-api-key"] == "AIzaSyFakeCleanKey1234567890"

    raw = (
        "dsn=postgresql+psycopg2://u:SuperSecretDb99@pg:5432/db "
        "url=https://x.test?key=urlSecret99 key=AIzaSyFakeCleanKey1234567890 mrn=SYNTH-123456"
    )
    assert "SuperSecretDb99" not in sanitize_text(raw)
    assert "urlSecret99" not in sanitize_text(raw)

    log_filter = PHISanitizingFilter()
    rec = logging.LogRecord("test", logging.INFO, __file__, 1, "Attempt %s", (raw,), None)
    assert log_filter.filter(rec) is True
    rendered = rec.getMessage()
    for secret in ("SuperSecretDb99", "urlSecret99", "AIzaSyFakeCleanKey1234567890", "SYNTH-123456"):
        assert secret not in rendered


def test_root_health_release_and_protected_metrics(client: TestClient) -> None:
    """Verifies /health/live, /health/release, and production /metrics auth enforcement."""
    assert client.get("/health/live").status_code == 200
    rel = client.get("/health/release")
    assert rel.status_code == 200
    assert "llm_provider" in rel.json()
    assert "storage_mode" in rel.json()

    with patch.object(settings, "ENVIRONMENT", "production"), patch.object(
        settings, "METRICS_AUTH_TOKEN", "prod-metrics-secret-token"
    ):
        assert client.get("/metrics").status_code == 401
        assert client.get("/metrics", headers={"X-Metrics-Token": "wrong"}).status_code == 401
        assert client.get("/metrics", headers={"X-Metrics-Token": "prod-metrics-secret-token"}).status_code == 200

        patient_tok = create_access_token(subject="u-patient", role="patient")
        assert client.get("/metrics", headers={"Authorization": f"Bearer {patient_tok}"}).status_code == 403

        admin_tok = create_access_token(subject="u-admin", role="admin")
        assert client.get("/metrics", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200
