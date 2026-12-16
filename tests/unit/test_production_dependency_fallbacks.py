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


def test_production_qdrant_failure_does_not_use_embedded_fallback() -> None:
    from backend.vector import store as vector_store

    with (
        patch.object(vector_store.settings, "ENVIRONMENT", "production"),
        patch.object(vector_store.settings, "QDRANT_API_KEY", "test-qdrant-key"),
        patch("backend.vector.store.get_embedding_provider", return_value=type("Embedder", (), {"dimensions": 384})()),
        patch("backend.vector.store.QdrantClient", side_effect=RuntimeError("qdrant unavailable")),
        pytest.raises(Patient360Exception, match="Production Qdrant connection failed"),
    ):
        vector_store.QdrantVectorStore()


def test_production_qdrant_does_not_create_a_missing_collection() -> None:
    from types import SimpleNamespace

    from backend.vector import store as vector_store

    client = type(
        "ReadOnlyQdrantClient",
        (),
        {
            "get_collections": lambda self: SimpleNamespace(collections=[]),
            "create_collection": lambda self, **kwargs: pytest.fail("production must not create a collection"),
        },
    )()
    embedder = type("Embedder", (), {"dimensions": 384})()

    with (
        patch.object(vector_store.settings, "ENVIRONMENT", "production"),
        patch("backend.vector.store.get_embedding_provider", return_value=embedder),
        pytest.raises(Patient360Exception, match="does not exist") as exc_info,
    ):
        vector_store.QdrantVectorStore(client=client, embedder=embedder)

    assert exc_info.value.code == "VECTOR_COLLECTION_MISSING"
    assert exc_info.value.status_code == 503
