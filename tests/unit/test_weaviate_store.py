"""Unit tests for Weaviate vector store adapter.

Uses a mocked Weaviate client; no live external service required.
"""

import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from backend.core.config import settings
from backend.core.exceptions import Patient360Exception
from backend.models.chunk import DocumentChunk
from backend.vector import VectorSearchResult
from backend.vector.embeddings import FastEmbedProvider
from backend.vector.weaviate_store import WeaviateVectorStore


class _FakeEmbedder:
    """Deterministic 384-dim embedder that avoids loading external models in unit tests."""

    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def embed_documents(self, documents: list[str]) -> list[list[float]]:
        return [[0.01] * self.dimensions for _ in documents]

    def embed_query(self, query: str) -> list[float]:
        return [0.01] * self.dimensions


def _make_chunk(
    chunk_id: str,
    document_id: str,
    patient_id: str | None,
    content: str,
    chunk_index: int = 0,
    page_number: int = 1,
) -> DocumentChunk:
    metadata: dict[str, str] = {
        "doc_title": "Synthetic Document",
        "doc_type": "patient_record",
        "doc_date": "2024-01-10",
    }
    if patient_id is not None:
        metadata["patient_id"] = patient_id
    return DocumentChunk(
        id=chunk_id,
        document_id=document_id,
        chunk_index=chunk_index,
        page_number=page_number,
        content=content,
        raw_content=content,
        token_count=len(content.split()),
        metadata_json=metadata,
    )


def _make_mock_client() -> tuple[MagicMock, MagicMock]:
    """Create a mock Weaviate client with collection-level mocking."""
    client = MagicMock()
    collection = MagicMock()
    client.collections.get.return_value = collection
    client.collections.list_all.return_value = {}
    collection.data.exists.return_value = False
    collection.data.delete_many.return_value = SimpleNamespace(
        failed=0, successful=1, matches=1, objects=None
    )
    return client, collection


def _make_search_object(
    chunk_id: str = "c1",
    document_id: str = "doc1",
    patient_id: str = "patient-a",
    distance: float = 0.1,
) -> MagicMock:
    obj = MagicMock()
    obj.properties = {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "patient_id": patient_id,
        "page_number": 1,
        "chunk_index": 0,
        "content": "Patient has EGFR mutation.",
        "raw_content": "Patient has EGFR mutation.",
        "token_count": 5,
        "doc_title": "Synthetic Document",
        "doc_type": "patient_record",
        "doc_date": "2024-01-10",
    }
    obj.metadata.distance = distance
    return obj


def _make_store(collection_name: str = "test_collection") -> tuple[WeaviateVectorStore, MagicMock]:
    client, collection = _make_mock_client()
    store = WeaviateVectorStore(
        client=client,
        embedder=_FakeEmbedder(),
        collection_name=collection_name,
    )
    return store, collection


def test_weaviate_vector_store_initialization() -> None:
    """Verifies WeaviateVectorStore can be instantiated with a mock client."""
    client, _ = _make_mock_client()
    embedder = FastEmbedProvider.get_instance()
    store = WeaviateVectorStore(
        client=client,
        embedder=embedder,
        collection_name="test_collection",
    )
    assert store.collection_name == "test_collection"
    assert store.embedder is embedder
    assert store.client is client


def test_weaviate_vector_store_uses_settings_defaults() -> None:
    """Verifies the store uses settings defaults when no args provided."""
    client, _ = _make_mock_client()
    with patch("backend.vector.weaviate_store.WeaviateVectorStore.ensure_collection"):
        store = WeaviateVectorStore(client=client)
    assert store.collection_name == settings.WEAVIATE_COLLECTION_NAME
    assert store.embedder.dimensions == settings.EMBEDDING_DIMENSIONS


def test_weaviate_creation_configuration() -> None:
    """Verifies collection creation is called with BYO vectors, COSINE, and required properties."""
    client, collection = _make_mock_client()
    store = WeaviateVectorStore(
        client=client, embedder=_FakeEmbedder(), collection_name="test_collection"
    )
    store.ensure_collection()

    assert client.collections.create.called
    create_call = client.collections.create.call_args
    assert create_call.kwargs["name"] == "test_collection"

    properties = {p.name: p for p in create_call.kwargs["properties"]}
    assert "patient_id" in properties
    assert "document_id" in properties
    assert "chunk_id" in properties
    assert "doc_date" in properties
    assert getattr(properties["patient_id"], "indexFilterable", None) is True
    assert getattr(properties["document_id"], "indexFilterable", None) is True

    vectors = create_call.kwargs["vectors"]
    vector_config = vectors.model_dump() if hasattr(vectors, "model_dump") else vars(vectors)
    # BYO vectors: vectorizer is NONE (no server-side vectorization)
    assert "none" in str(vector_config).lower()


def test_weaviate_ensure_collection_handles_dict_list_all() -> None:
    """Existing collections returned as a dict must be recognized without creating."""
    client, _ = _make_mock_client()
    client.collections.list_all.return_value = {"test_collection": object()}
    WeaviateVectorStore(client=client, embedder=_FakeEmbedder(), collection_name="test_collection")
    assert not client.collections.create.called


def test_weaviate_vector_store_upsert_chunks() -> None:
    """Verifies chunks are upserted with deterministic UUIDs and correct properties."""
    store, collection = _make_store()

    chunk1 = _make_chunk("c1", "doc1", "patient-a", "Patient has EGFR mutation.", 0, 1)
    chunk2 = _make_chunk("c2", "doc1", "patient-a", "Patient needs follow-up.", 1, 2)

    upserted = store.upsert_chunks([chunk1, chunk2])
    assert upserted == 2

    assert collection.data.insert.call_count == 2
    assert not collection.data.replace.called
    for call in collection.data.insert.call_args_list:
        kwargs = call.kwargs
        assert isinstance(uuid.UUID(kwargs["uuid"]), uuid.UUID)
        assert len(kwargs["vector"]) == 384
        props = kwargs["properties"]
        assert props["patient_id"] == "patient-a"
        assert props["document_id"] == "doc1"
        assert props["doc_date"] == "2024-01-10"
        assert props["chunk_id"]


def test_weaviate_vector_store_reingest_replaces_existing_uuid() -> None:
    """Re-ingestion updates the existing deterministic UUID instead of creating duplicates."""
    store, collection = _make_store()
    collection.data.exists.side_effect = lambda value: True

    chunk = _make_chunk("c1", "doc1", "patient-a", "Updated content.")
    store.upsert_chunks([chunk])

    assert not collection.data.insert.called
    assert collection.data.replace.call_count == 1
    replace_kwargs = collection.data.replace.call_args.kwargs
    assert replace_kwargs["uuid"] == store._deterministic_uuid("c1")
    assert replace_kwargs["properties"]["content"] == "Updated content."


def test_weaviate_vector_store_upsert_rejects_missing_patient_id() -> None:
    """Chunks without patient_id metadata must not become unsearchable/orphan vectors."""
    store, collection = _make_store()
    chunk = _make_chunk("c1", "doc1", None, "No patient attribution.")

    with pytest.raises(ValueError, match="patient_id metadata is required"):
        store.upsert_chunks([chunk])
    assert not collection.data.insert.called


def test_weaviate_vector_store_rejects_invalid_vector_dimensions() -> None:
    """Embeddings with a dimension other than 384 must be rejected."""
    client, collection = _make_mock_client()
    store = WeaviateVectorStore(
        client=client,
        embedder=_FakeEmbedder(dimensions=768),
        collection_name="test_collection",
    )
    chunk = _make_chunk("c1", "doc1", "patient-a", "Wrong dimensions.")

    with pytest.raises(ValueError, match="384 dimensions"):
        store.upsert_chunks([chunk])
    assert not collection.data.insert.called


def test_weaviate_vector_store_search_filters_by_patient() -> None:
    """Verifies vector search always applies the patient_id server-side filter."""
    store, collection = _make_store()
    collection.query.near_vector.return_value.objects = [_make_search_object()]

    results = store.search(query="EGFR mutation", patient_id="patient-a", top_k=5)

    assert len(results) == 1
    assert results[0].patient_id == "patient-a"
    assert results[0].chunk_id == "c1"
    assert results[0].document_id == "doc1"
    assert results[0].doc_title == "Synthetic Document"
    assert results[0].doc_date == "2024-01-10"
    assert results[0].score == pytest.approx(0.9)
    assert isinstance(results[0], VectorSearchResult)

    call_kwargs = collection.query.near_vector.call_args.kwargs
    assert "where" not in call_kwargs
    where_filter = call_kwargs["filters"]
    assert where_filter is not None
    assert where_filter.target == "patient_id"
    assert where_filter.value == "patient-a"


def test_weaviate_vector_store_search_drops_cross_patient_results() -> None:
    """Even if the server returned a foreign object, the adapter must not leak it."""
    store, collection = _make_store()
    collection.query.near_vector.return_value.objects = [
        _make_search_object(chunk_id="c1", patient_id="patient-a"),
        _make_search_object(chunk_id="c2", document_id="doc2", patient_id="patient-b"),
    ]

    results = store.search(query="test query", patient_id="patient-a", top_k=5)

    assert len(results) == 1
    assert all(r.patient_id == "patient-a" for r in results)


def test_weaviate_vector_store_search_empty_results() -> None:
    """Verifies empty search results are handled correctly."""
    store, collection = _make_store()
    collection.query.near_vector.return_value.objects = []

    results = store.search(query="EGFR mutation", patient_id="patient-a", top_k=5)
    assert results == []


def test_weaviate_vector_store_search_requires_patient_id() -> None:
    """Verifies search rejects missing/blank patient_id."""
    store, collection = _make_store()

    with pytest.raises(ValueError, match="patient_id is required"):
        store.search(query="test", patient_id="")

    with pytest.raises(ValueError, match="patient_id is required"):
        store.search(query="test", patient_id=None)  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="patient_id is required"):
        store.search(query="test", patient_id="   ")

    assert not collection.query.near_vector.called


def test_weaviate_vector_store_search_applies_score_threshold() -> None:
    """Verifies score_threshold maps to a Weaviate max distance and filters results."""
    store, collection = _make_store()
    collection.query.near_vector.return_value.objects = [
        _make_search_object(chunk_id="c1", distance=0.1),
        _make_search_object(chunk_id="c2", distance=0.8),
    ]

    results = store.search(
        query="EGFR mutation", patient_id="patient-a", top_k=5, score_threshold=0.5
    )

    assert [r.chunk_id for r in results] == ["c1"]
    call_kwargs = collection.query.near_vector.call_args.kwargs
    assert call_kwargs["distance"] == pytest.approx(0.5)


def test_weaviate_vector_store_delete_document_chunks() -> None:
    """Verifies document chunks are deleted by document ID."""
    store, collection = _make_store()

    store.delete_document_chunks("doc1")

    collection.data.delete_many.assert_called_once()
    where_filter = collection.data.delete_many.call_args.kwargs["where"]
    assert where_filter.target == "document_id"
    assert where_filter.value == "doc1"


def test_weaviate_vector_store_delete_document_scoped_to_patient() -> None:
    """When a patient_id is provided, document deletion includes both filters."""
    store, collection = _make_store()

    store.delete_document_chunks("doc1", patient_id="patient-a")

    where_filter = collection.data.delete_many.call_args.kwargs["where"]
    targets = {clause.target: clause.value for clause in where_filter.filters}
    assert targets == {"document_id": "doc1", "patient_id": "patient-a"}


def test_weaviate_vector_store_delete_requires_identifiers() -> None:
    """Deletion must fail closed on empty identifiers."""
    store, collection = _make_store()

    with pytest.raises(ValueError, match="document_id is required"):
        store.delete_document_chunks("")
    with pytest.raises(ValueError, match="document_id is required"):
        store.delete_document_chunks("   ")
    with pytest.raises(ValueError, match="patient_id is required"):
        store.delete_patient_chunks("")
    with pytest.raises(ValueError, match="patient_id is required"):
        store.delete_patient_chunks("   ")
    with pytest.raises(ValueError, match="patient_id must be non-empty"):
        store.delete_document_chunks("doc1", patient_id="  ")
    assert not collection.data.delete_many.called


def test_weaviate_vector_store_delete_reports_partial_failure() -> None:
    """Partial/failed deletions must not be reported as success."""
    store, collection = _make_store()
    collection.data.delete_many.return_value = SimpleNamespace(
        failed=1, successful=0, matches=1, objects=None
    )

    with pytest.raises(Patient360Exception, match="failed to delete"):
        store.delete_document_chunks("doc1")
    with pytest.raises(Patient360Exception, match="failed to delete"):
        store.delete_patient_chunks("patient-a")


def test_weaviate_vector_store_delete_patient_chunks() -> None:
    """Verifies patient chunks are deleted by patient ID."""
    store, collection = _make_store()

    store.delete_patient_chunks("patient-a")

    collection.data.delete_many.assert_called_once()
    where_filter = collection.data.delete_many.call_args.kwargs["where"]
    assert where_filter.target == "patient_id"
    assert where_filter.value == "patient-a"


def test_weaviate_vector_store_get_collection_stats() -> None:
    """Verifies collection stats are returned using the v4 aggregate API."""
    store, collection = _make_store()
    collection.aggregate.over_all.return_value = SimpleNamespace(total_count=5)

    stats = store.get_collection_stats()
    assert stats["collection_name"] == "test_collection"
    assert stats["status"] == "UP"
    assert stats["vectors_count"] == 5
    assert stats["dimensions"] == 384
    collection.aggregate.over_all.assert_called_once_with(total_count=True)


def test_weaviate_vector_store_missing_config() -> None:
    """Verifies production mode requires WEAVIATE_API_KEY."""
    original_env = settings.WEAVIATE_API_KEY
    original_env_url = settings.WEAVIATE_URL
    original_env_name = settings.WEAVIATE_COLLECTION_NAME
    original_env_production = settings.ENVIRONMENT

    try:
        settings.WEAVIATE_API_KEY = ""
        settings.WEAVIATE_URL = "https://example.weaviate.cloud"
        settings.WEAVIATE_COLLECTION_NAME = "test_collection"
        settings.ENVIRONMENT = "production"

        with pytest.raises(Patient360Exception, match="WEAVIATE_API_KEY is required"):
            WeaviateVectorStore()
    finally:
        settings.WEAVIATE_API_KEY = original_env
        settings.WEAVIATE_URL = original_env_url
        settings.WEAVIATE_COLLECTION_NAME = original_env_name
        settings.ENVIRONMENT = original_env_production


def test_weaviate_vector_store_testing_mode_uses_noop_client() -> None:
    """Testing mode uses a noop Weaviate client instead of requiring injection."""
    original_env = settings.ENVIRONMENT
    try:
        settings.ENVIRONMENT = "testing"
        store = WeaviateVectorStore()
        assert store.is_embedded is True
        assert store.client is not None
        # Noop client should return empty results
        results = store.search(query="test", patient_id="patient-a", top_k=5)
        assert results == []
    finally:
        settings.ENVIRONMENT = original_env


def test_weaviate_vector_store_missing_collection_production() -> None:
    """Verifies production mode raises when collection doesn't exist."""
    client, _ = _make_mock_client()
    client.collections.list_all.return_value = {}  # No collections exist

    original_env = settings.ENVIRONMENT
    try:
        settings.ENVIRONMENT = "production"
        with pytest.raises(Patient360Exception, match="does not exist"):
            WeaviateVectorStore(
                client=client, embedder=_FakeEmbedder(), collection_name="missing_collection"
            )
    finally:
        settings.ENVIRONMENT = original_env


def test_weaviate_vector_store_deterministic_uuid() -> None:
    """Verifies same chunk_id produces same UUID on re-ingestion."""
    store, _ = _make_store()

    uuid1 = store._deterministic_uuid("chunk-123")
    uuid2 = store._deterministic_uuid("chunk-123")
    uuid3 = store._deterministic_uuid("chunk-456")

    assert uuid1 == uuid2
    assert uuid1 != uuid3
    assert isinstance(uuid.UUID(uuid1), uuid.UUID)


def test_weaviate_vector_store_get_collection_stats_error() -> None:
    """Verifies stats error handling does not leak raw exception text."""
    store, collection = _make_store()
    collection.aggregate.over_all.side_effect = Exception(
        "Connection error to https://secret-host.example?api_key=secret"
    )

    stats = store.get_collection_stats()
    assert stats["status"] == "DOWN"
    assert stats["error"] == "Exception"
    assert "secret" not in str(stats)


def test_weaviate_vector_store_close_releases_client() -> None:
    """Verifies close() closes the client exactly once and tolerates close errors."""
    store, _ = _make_store()
    store.close()
    assert store.client.close.call_count == 1

    store.client.close.side_effect = RuntimeError("close failed")
    store.close()  # must not raise


def test_weaviate_connect_cloud_uses_documented_helper() -> None:
    """Cloud connections use connect_to_weaviate_cloud with AuthApiKey and timeouts."""
    from weaviate.auth import AuthApiKey

    mock_client = MagicMock()
    mock_client.collections.list_all.return_value = {"test_collection": object()}

    with (
        patch.object(settings, "ENVIRONMENT", "production"),
        patch.object(settings, "WEAVIATE_URL", "example-cluster.weaviate.cloud"),
        patch.object(settings, "WEAVIATE_API_KEY", "test-weaviate-key"),
        patch.object(
            settings, "WEAVIATE_COLLECTION_NAME", "test_collection"
        ),
        patch(
            "backend.vector.weaviate_store.weaviate.connect_to_weaviate_cloud",
            return_value=mock_client,
        ) as connect_mock,
    ):
        store = WeaviateVectorStore(embedder=_FakeEmbedder())

    assert store.client is mock_client
    connect_mock.assert_called_once()
    call_kwargs = connect_mock.call_args.kwargs
    assert call_kwargs["cluster_url"] == "example-cluster.weaviate.cloud"
    assert isinstance(call_kwargs["auth_credentials"], AuthApiKey)
    assert call_kwargs["additional_config"] is not None


def test_weaviate_connect_failure_blocks_startup_without_leaking_details() -> None:
    """Connection failures fail closed even with dev fallbacks enabled and hide raw errors."""
    with (
        patch.object(settings, "ENVIRONMENT", "development"),
        patch.object(settings, "ALLOW_DEV_FALLBACKS", True),
        patch.object(settings, "WEAVIATE_URL", "example-cluster.weaviate.cloud"),
        patch.object(settings, "WEAVIATE_API_KEY", "test-weaviate-key"),
        patch(
            "backend.vector.weaviate_store.weaviate.connect_to_weaviate_cloud",
            side_effect=RuntimeError("connect failed for https://secret?api_key=secret"),
        ),
    ):
        with pytest.raises(Patient360Exception) as exc_info:
            WeaviateVectorStore(embedder=_FakeEmbedder())

    assert exc_info.value.code == "VECTOR_STORE_UNAVAILABLE"
    assert "secret" not in str(exc_info.value)


def test_weaviate_connect_local_when_no_url() -> None:
    """Without WEAVIATE_URL the adapter connects to the configured local instance."""
    mock_client = MagicMock()
    mock_client.collections.list_all.return_value = {"test_collection": object()}

    with (
        patch.object(settings, "ENVIRONMENT", "development"),
        patch.object(settings, "WEAVIATE_URL", ""),
        patch.object(settings, "WEAVIATE_HOST", "localhost"),
        patch.object(settings, "WEAVIATE_PORT", 8080),
        patch.object(settings, "WEAVIATE_GRPC_PORT", 50051),
        patch.object(settings, "WEAVIATE_COLLECTION_NAME", "test_collection"),
        patch(
            "backend.vector.weaviate_store.weaviate.connect_to_local",
            return_value=mock_client,
        ) as connect_mock,
    ):
        WeaviateVectorStore(embedder=_FakeEmbedder())

    call_kwargs = connect_mock.call_args.kwargs
    assert call_kwargs["host"] == "localhost"
    assert call_kwargs["port"] == 8080
    assert call_kwargs["grpc_port"] == 50051


def test_weaviate_vector_store_wraps_runtime_errors_as_503() -> None:
    """Transient runtime Weaviate errors must map to safe 503 VECTOR_STORE_UNAVAILABLE."""
    store, collection = _make_store()
    chunk = _make_chunk("c1", "doc1", "patient-a", "Clinical finding.")

    collection.data.exists.side_effect = RuntimeError("timeout https://secret-cluster")
    with pytest.raises(Patient360Exception) as upsert_exc:
        store.upsert_chunks([chunk])
    assert upsert_exc.value.status_code == 503
    assert upsert_exc.value.code == "VECTOR_STORE_UNAVAILABLE"
    assert "secret-cluster" not in str(upsert_exc.value)

    collection.query.near_vector.side_effect = RuntimeError("network reset https://secret-cluster")
    with pytest.raises(Patient360Exception) as search_exc:
        store.search(query="finding", patient_id="patient-a")
    assert search_exc.value.status_code == 503
    assert search_exc.value.code == "VECTOR_STORE_UNAVAILABLE"
    assert "secret-cluster" not in str(search_exc.value)

    collection.data.delete_many.side_effect = RuntimeError("socket closed")
    with pytest.raises(Patient360Exception) as del_doc_exc:
        store.delete_document_chunks("doc1", patient_id="patient-a")
    assert del_doc_exc.value.status_code == 503
    assert del_doc_exc.value.code == "VECTOR_STORE_UNAVAILABLE"

    with pytest.raises(Patient360Exception) as del_pat_exc:
        store.delete_patient_chunks("patient-a")
    assert del_pat_exc.value.status_code == 503
    assert del_pat_exc.value.code == "VECTOR_STORE_UNAVAILABLE"


def test_weaviate_vector_store_close_instance_resets_singleton() -> None:
    """close_instance() closes the underlying client and resets the singleton reference."""
    store, _ = _make_store()
    original = WeaviateVectorStore._instance
    WeaviateVectorStore._instance = store
    try:
        WeaviateVectorStore.close_instance()
        assert WeaviateVectorStore._instance is None
        store.client.close.assert_called_once()
    finally:
        WeaviateVectorStore._instance = original


def test_get_hybrid_retrieval_service_fails_closed_in_production() -> None:
    """Production must never silently fall back to vector_store=None on Weaviate outage."""
    import backend.retrieval.service as retrieval_mod

    original_singleton = retrieval_mod._retrieval_service
    retrieval_mod._retrieval_service = None
    try:
        with (
            patch.object(settings, "ENVIRONMENT", "production"),
            patch.object(settings, "ALLOW_DEV_FALLBACKS", False),
            patch(
                "backend.retrieval.service.get_weaviate_vector_store",
                side_effect=Patient360Exception(
                    message="Weaviate unavailable",
                    code="VECTOR_STORE_UNAVAILABLE",
                    status_code=503,
                ),
            ),
        ):
            with pytest.raises(Patient360Exception) as exc_info:
                retrieval_mod.get_hybrid_retrieval_service()
            assert exc_info.value.code == "VECTOR_STORE_UNAVAILABLE"
            assert retrieval_mod._retrieval_service is None
    finally:
        retrieval_mod._retrieval_service = original_singleton
