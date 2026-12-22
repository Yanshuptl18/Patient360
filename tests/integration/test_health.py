"""Integration tests for root and health probe endpoints."""

from unittest.mock import patch

from fastapi.testclient import TestClient


def test_root_endpoint(client: TestClient) -> None:
    """Verifies root endpoint returns project metadata."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "project" in data
    assert "Patient360" in data["project"]
    assert "health_url" in data
    assert "notice" in data


def test_basic_health_endpoint(client: TestClient) -> None:
    """Verifies basic /health liveness probe."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "OK"
    assert "version" in data


def test_versioned_liveness_endpoint_does_not_probe_dependencies(client: TestClient) -> None:
    with patch("backend.api.v1.health.check_database_connection", side_effect=AssertionError("probed database")):
        response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "OK"


def test_detailed_health_endpoint(client: TestClient) -> None:
    """Verifies /api/v1/health returns structured component health."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ["HEALTHY", "DEGRADED", "UNHEALTHY"]
    assert "components" in data
    assert "database" in data["components"]
    assert "vector_store" in data["components"]
    assert "storage" in data["components"]
    assert "llm_provider" in data["components"]
    assert data["components"]["storage"]["status"] == "UP"
    assert data["components"]["llm_provider"]["status"] in ["UP", "DOWN"]


def test_detailed_health_endpoint_returns_503_when_dependencies_are_down(client: TestClient) -> None:
    with (
        patch("backend.api.v1.health.check_database_connection", return_value=(False, 1, "unavailable")),
        patch("backend.api.v1.health.check_weaviate_health", return_value=(False, 1, "unavailable")),
        patch("backend.api.v1.health.check_storage_health", return_value=(False, 1, "unavailable")),
        patch("backend.api.v1.health.check_llm_health", return_value=(False, 1, "unavailable")),
        patch("backend.api.v1.health.check_ingestion_queue_health", return_value=(False, 1, "unavailable")),
    ):
        response = client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json()["status"] == "UNHEALTHY"


def test_readiness_alias_returns_503_when_dependencies_are_down(client: TestClient) -> None:
    with (
        patch("backend.api.v1.health.check_database_connection", return_value=(False, 1, "unavailable")),
        patch("backend.api.v1.health.check_weaviate_health", return_value=(False, 1, "unavailable")),
        patch("backend.api.v1.health.check_storage_health", return_value=(False, 1, "unavailable")),
        patch("backend.api.v1.health.check_llm_health", return_value=(False, 1, "unavailable")),
        patch("backend.api.v1.health.check_ingestion_queue_health", return_value=(False, 1, "unavailable")),
    ):
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "UNHEALTHY"


def test_check_weaviate_health_fails_when_stats_status_down(monkeypatch) -> None:
    """Non-production Weaviate health probe must return False when collection status is DOWN."""
    import backend.api.v1.health as health_mod

    class _DownStore:
        def get_collection_stats(self) -> dict[str, str]:
            return {"status": "DOWN"}

    monkeypatch.setattr(health_mod.settings, "ENVIRONMENT", "development")
    with patch("backend.vector.weaviate_store.get_weaviate_vector_store", return_value=_DownStore()):
        ok, _, msg = health_mod.check_weaviate_health()
    assert ok is False
    assert "unavailable" in msg.lower()


def test_gemini_provider_strips_key_whitespace_and_formats_health_error() -> None:
    """GeminiLLMProvider trims accidental key whitespace and formats JSON error responses cleanly."""
    from types import SimpleNamespace

    from backend.rag.llm import GeminiLLMProvider

    provider = GeminiLLMProvider(api_key="  test-key-value  ", model_name=" gemini-2.5-flash-lite ")
    assert provider.api_key == "test-key-value"
    assert provider.model_name == "gemini-2.5-flash-lite"

    mock_response = SimpleNamespace(
        status_code=401,
        text='{"error": {"message": "API key not valid."}}',
        json=lambda: {"error": {"message": "API key not valid."}},
    )
    with patch("backend.rag.llm.httpx.Client") as client_cls:
        client_cls.return_value.__enter__.return_value.get.return_value = mock_response
        ok, _, message = provider.check_health()
    assert ok is False
    assert "HTTP 401: API key not valid." in message


def test_check_storage_health_creates_missing_directory(tmp_path, monkeypatch) -> None:
    """Cold-start probe initializes a missing local/ephemeral storage folder before writing."""
    import backend.api.v1.health as health_mod

    missing_dir = tmp_path / "cold_start_docs" / "nested"
    assert not missing_dir.exists()
    monkeypatch.setattr(health_mod.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(health_mod.settings, "STORAGE_MODE", "ephemeral")
    monkeypatch.setattr(health_mod.settings, "EPHEMERAL_STORAGE_ACKNOWLEDGED", True)
    monkeypatch.setattr(health_mod.settings, "STORAGE_LOCAL_PATH", str(missing_dir))

    ok, _, message = health_mod.check_storage_health()
    assert ok is True
    assert missing_dir.exists()
    assert "NOT durable" in message
    # Probe temp file must be cleaned up
    assert list(missing_dir.glob(".probe_check_*.tmp")) == []


def test_check_storage_health_fails_when_storage_unwritable(tmp_path, monkeypatch) -> None:
    """Storage probe still returns DOWN when the directory cannot be created or written."""
    from pathlib import Path

    import backend.api.v1.health as health_mod

    bad_dir = tmp_path / "unwritable_docs"
    monkeypatch.setattr(health_mod.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(health_mod.settings, "STORAGE_LOCAL_PATH", str(bad_dir))
    with patch.object(Path, "write_text", side_effect=OSError("Read-only file system")):
        ok, _, message = health_mod.check_storage_health()
    assert ok is False
    assert "Storage write check failed" in message


def test_check_storage_health_rejects_unacknowledged_ephemeral_prod(tmp_path, monkeypatch) -> None:
    """Ephemeral storage in production remains DOWN unless explicitly acknowledged."""
    import backend.api.v1.health as health_mod

    eph_dir = tmp_path / "eph_docs"
    monkeypatch.setattr(health_mod.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(health_mod.settings, "STORAGE_MODE", "ephemeral")
    monkeypatch.setattr(health_mod.settings, "EPHEMERAL_STORAGE_ACKNOWLEDGED", False)
    monkeypatch.setattr(health_mod.settings, "STORAGE_LOCAL_PATH", str(eph_dir))

    ok, _, message = health_mod.check_storage_health()
    assert ok is False
    assert "EPHEMERAL_STORAGE_ACKNOWLEDGED" in message
