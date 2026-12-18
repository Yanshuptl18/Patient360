"""Read-only Weaviate connection verification tests.

Uses the actual application configuration from .env to verify Weaviate Cloud connectivity.
No collections are created, modified, or deleted. No vectors are inserted.

Tests are skipped when Weaviate credentials are not configured so the suite remains safe for
environments without live secrets.
"""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import weaviate
from weaviate.auth import AuthApiKey
from weaviate.client import WeaviateClient
from weaviate.config import AdditionalConfig, Timeout

from backend.core.config import settings

_HAS_WEAVIATE_CONFIG = bool(settings.WEAVIATE_URL and settings.WEAVIATE_API_KEY)

requires_weaviate = pytest.mark.skipif(
    not _HAS_WEAVIATE_CONFIG,
    reason="WEAVIATE_URL/WEAVIATE_API_KEY not configured; live Weaviate checks skipped",
)


@requires_weaviate
def test_env_has_weaviate_url() -> None:
    """WEAVIATE_URL must be a valid HTTP(S) URL or hostname when configured."""
    from urllib.parse import urlsplit

    raw_url = settings.WEAVIATE_URL.strip()
    assert raw_url, "WEAVIATE_URL must be set in .env"
    normalized = raw_url if "://" in raw_url else f"https://{raw_url}"
    parsed = urlsplit(normalized)
    assert parsed.scheme in {"http", "https"} and parsed.hostname and " " not in raw_url


@requires_weaviate
def test_env_has_weaviate_api_key() -> None:
    """WEAVIATE_API_KEY must be non-empty without surrounding whitespace when configured."""
    assert settings.WEAVIATE_API_KEY, "WEAVIATE_API_KEY must be set in .env"
    assert settings.WEAVIATE_API_KEY == settings.WEAVIATE_API_KEY.strip()


def _connect_read_only() -> WeaviateClient:
    """Connect using the documented v4 Weaviate Cloud helper with API-key auth."""
    return weaviate.connect_to_weaviate_cloud(
        cluster_url=settings.WEAVIATE_URL.strip(),
        auth_credentials=AuthApiKey(api_key=settings.WEAVIATE_API_KEY.strip()),
        additional_config=AdditionalConfig(timeout=Timeout(init=10, query=20, insert=20)),
    )


@pytest.fixture(scope="module")
def live_client() -> Iterator[WeaviateClient]:
    """Share one read-only Weaviate client across live verification tests in this module."""
    client = _connect_read_only()
    try:
        yield client
    finally:
        client.close()


@requires_weaviate
def test_weaviate_connection_live(live_client: WeaviateClient) -> None:
    """Live connection to Weaviate Cloud cluster is authenticated and ready."""
    assert live_client.is_ready(), "Weaviate cluster is not ready"

    try:
        meta = live_client.get_meta()
        version = meta.get("version") if isinstance(meta, dict) else None
    except Exception:
        version = None
    assert version, "Weaviate server version was not reported"

    collections = live_client.collections.list_all()
    assert collections is not None, "Collection listing should not return None"
    assert isinstance(collections, dict), "Collection listing should be a mapping of name to config"
    # Only collection names are logged and no credentials/URLs are included.
    print(f"Existing collections: {sorted(collections.keys())}")


@requires_weaviate
def test_weaviate_collection_exists(live_client: WeaviateClient) -> None:
    """Check if Patient360Chunks collection exists (read-only; never creates it)."""
    collections = live_client.collections.list_all()
    names = sorted(collections.keys())
    if settings.WEAVIATE_COLLECTION_NAME not in names:
        pytest.skip(
            "COLLECTION NOT FOUND — CREATION DEFERRED TO A LATER APPROVED PHASE "
            f"(existing collections: {names})"
        )
    assert settings.WEAVIATE_COLLECTION_NAME in names


@requires_weaviate
def test_weaviate_collection_schema(live_client: WeaviateClient) -> None:
    """Verify Weaviate collection schema and vector configuration if the collection exists."""
    collections = live_client.collections.list_all()
    if settings.WEAVIATE_COLLECTION_NAME not in collections:
        pytest.skip(
            "COLLECTION NOT FOUND — CREATION DEFERRED TO A LATER APPROVED PHASE"
        )

    collection = live_client.collections.get(settings.WEAVIATE_COLLECTION_NAME)
    config = collection.config.get()
    prop_names = sorted(p.name for p in config.properties)
    assert "patient_id" in prop_names, f"patient_id property not found. Properties: {prop_names}"
    assert "document_id" in prop_names, f"document_id property not found. Properties: {prop_names}"
    assert "chunk_id" in prop_names, f"chunk_id property not found. Properties: {prop_names}"

    vectors = getattr(config, "vector_config", None)
    assert vectors is not None, "Collection vector configuration is missing"
    # BYO vectors: vectorizer should be NONE
    default_vector = vectors.get("default")
    assert default_vector is not None
    vectorizer = getattr(default_vector, "vectorizer", None)
    assert vectorizer is not None
    assert str(vectorizer.vectorizer).lower() in ("none", "vectorizers.none")
    print(f"Collection '{config.name}' properties verified: {prop_names}")
    print(f"Vectorizer: {vectorizer.vectorizer}")
