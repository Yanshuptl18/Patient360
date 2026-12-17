"""Production must fail closed when managed infrastructure is unavailable."""

from unittest.mock import patch

import pytest

from backend.core.exceptions import Patient360Exception


def test_production_database_failure_does_not_use_sqlite_fallback() -> None:
    import backend.core.database as database

    with (
        patch.object(database.settings, "ENVIRONMENT", "production"),
        patch("backend.core.database.create_engine", side_effect=RuntimeError("database unavailable")),
        pytest.raises(RuntimeError, match="Production PostgreSQL connection failed"),
    ):
        database._create_robust_engine()


def test_production_weaviate_failure_does_not_use_embedded_fallback() -> None:
    from backend.vector import weaviate_store as vector_store

    with (
        patch.object(vector_store.settings, "ENVIRONMENT", "production"),
        patch.object(vector_store.settings, "WEAVIATE_API_KEY", "test-weaviate-key"),
        patch(
            "backend.vector.weaviate_store.get_embedding_provider",
            return_value=type("Embedder", (), {"dimensions": 384})(),
        ),
        patch(
            "backend.vector.weaviate_store.weaviate.connect_to_weaviate_cloud",
            side_effect=RuntimeError("weaviate unavailable"),
        ),
        pytest.raises(Patient360Exception, match="application startup is blocked"),
    ):
        vector_store.WeaviateVectorStore()


def test_production_weaviate_does_not_create_a_missing_collection() -> None:
    from unittest.mock import MagicMock

    from backend.vector import weaviate_store as vector_store

    client = MagicMock()
    client.collections.list_all.return_value = {}
    embedder = type("Embedder", (), {"dimensions": 384})()

    with (
        patch.object(vector_store.settings, "ENVIRONMENT", "production"),
        patch(
            "backend.vector.weaviate_store.get_embedding_provider", return_value=embedder
        ),
        pytest.raises(Patient360Exception, match="does not exist") as exc_info,
    ):
        vector_store.WeaviateVectorStore(client=client, embedder=embedder)

    assert exc_info.value.code == "VECTOR_COLLECTION_MISSING"
    assert exc_info.value.status_code == 503
