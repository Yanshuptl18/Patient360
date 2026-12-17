"""Weaviate vector store adapter with collection management, isolated search, and CRUD operations.

Uses Weaviate v4 API (weaviate-client) as the sole vector backend for Patient360.
"""

import logging
import uuid
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, ClassVar
from urllib.parse import urlparse

import weaviate
from weaviate.auth import AuthApiKey
from weaviate.classes.config import (
    Configure,
    DataType,
    Property,
)
from weaviate.classes.query import Filter, MetadataQuery
from weaviate.client import WeaviateClient
from weaviate.config import AdditionalConfig, Timeout

from backend.core.config import settings
from backend.core.exceptions import Patient360Exception
from backend.models.chunk import DocumentChunk
from backend.vector.embeddings import FastEmbedProvider, get_embedding_provider

logger = logging.getLogger(__name__)


@dataclass
class VectorSearchResult:
    """Retrieved document chunk with cosine similarity score and metadata."""

    chunk_id: str
    document_id: str
    patient_id: str | None
    page_number: int
    chunk_index: int
    content: str
    raw_content: str
    score: float
    doc_title: str
    doc_type: str
    doc_date: str | None

# Deterministic UUID namespace for content-addressed vector IDs.
# Using a fixed namespace ensures that re-ingesting the same document chunk
# produces the same UUID, preventing duplicate vectors in Weaviate.
_WEAVIATE_UUID_NAMESPACE = uuid.UUID("6a3b9c1d-2e40-3f7a-8c9b-0123456789ab")

# Connection and query timeouts (seconds) so a stalled cluster cannot hang a worker.
_WEAVIATE_INIT_TIMEOUT = 10
_WEAVIATE_QUERY_TIMEOUT = 20
_WEAVIATE_INSERT_TIMEOUT = 20


class _NoopWeaviateClient:
    """No-op Weaviate client for testing mode.

    All operations are no-ops: collections are empty, search returns nothing,
    upserts and deletes are silently ignored, and stats report zero vectors.
    This allows integration tests to run without a live Weaviate cluster.
    """

    def __init__(self) -> None:
        self.collections = _NoopCollections()

    def close(self) -> None:
        pass


class _NoopCollections:
    def list_all(self) -> dict:
        return {}

    def get(self, name: str) -> "_NoopCollection":
        return _NoopCollection(name)

    def create(self, **kwargs: Any) -> None:
        pass


class _NoopCollection:
    def __init__(self, name: str) -> None:
        self.name = name

    @property
    def config(self) -> "_NoopCollectionConfig":
        return _NoopCollectionConfig()

    @property
    def data(self) -> "_NoopData":
        return _NoopData()

    @property
    def query(self) -> "_NoopQuery":
        return _NoopQuery()

    @property
    def aggregate(self) -> "_NoopAggregate":
        return _NoopAggregate()


class _NoopCollectionConfig:
    @property
    def get(self) -> "_NoopCollectionConfigGet":
        return _NoopCollectionConfigGet()


class _NoopCollectionConfigGet:
    name = ""
    properties: list = []
    vectors = None


class _NoopData:
    def insert(self, **kwargs: Any) -> str:
        import uuid as _uuid

        return str(_uuid.uuid4())

    def replace(self, uuid: str, **kwargs: Any) -> None:
        pass

    def exists(self, uuid: str) -> bool:
        return False

    def delete_many(self, where: Any) -> SimpleNamespace:
        return SimpleNamespace(failed=0, successful=0, matches=0, objects=None)


class _NoopQuery:
    def near_vector(self, **kwargs: Any) -> "_NoopQueryReturn":
        return _NoopQueryReturn()


class _NoopQueryReturn:
    objects: list = []


class _NoopAggregate:
    def over_all(self, **kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(total_count=0)


class WeaviateVectorStore:
    """
    Weaviate vector store adapter managing collection lifecycles, vector operations,
    isolated patient payload filtering, and dense semantic retrieval.

    Mirrors the previous vector store interface for backward compatibility.
    """

    _instance: ClassVar["WeaviateVectorStore | None"] = None

    def __init__(
        self,
        client: Any = None,
        embedder: FastEmbedProvider | None = None,
        collection_name: str | None = None,
    ) -> None:
        self.collection_name = collection_name or settings.WEAVIATE_COLLECTION_NAME
        self.embedder = embedder or get_embedding_provider()

        self.client: Any
        if client is not None:
            self.client = client
            self.is_embedded = False
        elif settings.ENVIRONMENT == "testing":
            # Testing mode: use a noop in-memory client so integration tests can run
            # without a live Weaviate cluster. Callers that need real vector operations
            # must inject a client or point to a live Weaviate instance.
            self.client = _NoopWeaviateClient()
            self.is_embedded = True
        else:
            self.client = self._connect()
            self.is_embedded = False

        self.ensure_collection()

    @staticmethod
    def _build_additional_config() -> AdditionalConfig:
        return AdditionalConfig(
            timeout=Timeout(
                init=_WEAVIATE_INIT_TIMEOUT,
                query=_WEAVIATE_QUERY_TIMEOUT,
                insert=_WEAVIATE_INSERT_TIMEOUT,
            )
        )

    def _connect(self) -> WeaviateClient:
        """Create an authenticated Weaviate client using the documented v4 helpers.

        Weaviate Cloud clusters expose gRPC on port 443 behind the ``grpc-<cluster>``
        host; ``connect_to_weaviate_cloud`` derives that endpoint. Local instances use
        ``connect_to_local``/``connect_to_custom``.
        """
        if settings.is_production and not settings.WEAVIATE_API_KEY:
            raise Patient360Exception(
                message="WEAVIATE_API_KEY is required in production mode.",
                code="WEAVIATE_API_KEY_REQUIRED",
                status_code=503,
            )

        api_key = (settings.WEAVIATE_API_KEY or "").strip()
        additional_config = self._build_additional_config()
        raw_url = (settings.WEAVIATE_URL or "").strip()

        try:
            if raw_url:
                normalized = raw_url if raw_url.startswith("http") else f"https://{raw_url}"
                parsed = urlparse(normalized)
                if parsed.scheme != "https":
                    if not api_key:
                        auth: AuthApiKey | None = None
                    else:
                        auth = AuthApiKey(api_key=api_key)
                    self._log_connection_target("local")
                    return weaviate.connect_to_custom(
                        http_host=parsed.hostname or settings.WEAVIATE_HOST,
                        http_port=parsed.port or settings.WEAVIATE_PORT,
                        http_secure=False,
                        grpc_host=parsed.hostname or settings.WEAVIATE_HOST,
                        grpc_port=settings.WEAVIATE_GRPC_PORT,
                        grpc_secure=False,
                        auth_credentials=auth,
                        additional_config=additional_config,
                    )
                if not api_key:
                    raise Patient360Exception(
                        message="WEAVIATE_API_KEY is required for Weaviate Cloud connections.",
                        code="WEAVIATE_API_KEY_REQUIRED",
                        status_code=503,
                    )
                self._log_connection_target("weaviate-cloud")
                return weaviate.connect_to_weaviate_cloud(
                    cluster_url=parsed.netloc or raw_url,
                    auth_credentials=AuthApiKey(api_key=api_key),
                    additional_config=additional_config,
                )

            if not api_key:
                auth = None
            else:
                auth = AuthApiKey(api_key=api_key)
            self._log_connection_target("local")
            return weaviate.connect_to_local(
                host=settings.WEAVIATE_HOST,
                port=settings.WEAVIATE_PORT,
                grpc_port=settings.WEAVIATE_GRPC_PORT,
                auth_credentials=auth,
                additional_config=additional_config,
            )
        except Patient360Exception:
            raise
        except Exception as err:
            # Never log raw exception text: it may contain connection strings or credentials.
            logger.error(
                "Weaviate connection failed (%s); refusing silent fallback because no embedded "
                "Weaviate provider is available.",
                type(err).__name__,
            )
            raise Patient360Exception(
                message="Configured Weaviate vector store connection failed; application startup is blocked.",
                code="VECTOR_STORE_UNAVAILABLE",
                status_code=503,
            ) from err

    @staticmethod
    def _log_connection_target(kind: str) -> None:
        logger.info("Connected to Weaviate vector store service (%s).", kind)

    @classmethod
    def get_instance(cls) -> "WeaviateVectorStore":
        """Singleton accessor for vector store."""
        if cls._instance is None:
            cls._instance = WeaviateVectorStore()
        return cls._instance

    def close(self) -> None:
        """Closes the underlying Weaviate client and releases HTTP/gRPC resources."""
        client = getattr(self, "client", None)
        if client is None:
            return
        close = getattr(client, "close", None)
        if close is None:
            return
        try:
            close()
        except Exception as err:
            logger.warning("Error while closing Weaviate client (%s).", type(err).__name__)

    @classmethod
    def close_instance(cls) -> None:
        """Closes and clears the cached singleton WeaviateVectorStore if initialized."""
        instance = cls._instance
        if instance is not None:
            instance.close()
            cls._instance = None

    def ensure_collection(self) -> None:
        """
        Ensures the vector collection exists with 384-dim Cosine metrics.
        Creates properties for patient_id and document_id filtering.
        """
        try:
            collections = self.client.collections.list_all()
            if isinstance(collections, dict):
                exists = self.collection_name in collections
            else:
                exists = any(
                    getattr(collection, "name", None) == self.collection_name
                    for collection in collections
                )

            if not exists:
                if settings.is_production:
                    raise Patient360Exception(
                        message="The configured production Weaviate collection does not exist; create or verify it through the approved provider workflow.",
                        code="VECTOR_COLLECTION_MISSING",
                        status_code=503,
                    )
                logger.info(
                    "Creating Weaviate collection '%s' (dim=%s, distance=Cosine)",
                    self.collection_name,
                    self.embedder.dimensions,
                )
                self.client.collections.create(
                    name=self.collection_name,
                    description="Patient360 document chunks with 384-dim cosine vectors",
                    properties=[
                        Property(
                            name="patient_id",
                            data_type=DataType.TEXT,
                            index_filterable=True,
                            index_searchable=False,
                        ),
                        Property(
                            name="document_id",
                            data_type=DataType.TEXT,
                            index_filterable=True,
                            index_searchable=False,
                        ),
                        Property(
                            name="chunk_id",
                            data_type=DataType.TEXT,
                            index_filterable=True,
                            index_searchable=False,
                        ),
                        Property(
                            name="content",
                            data_type=DataType.TEXT,
                            index_filterable=False,
                            index_searchable=False,
                        ),
                        Property(
                            name="raw_content",
                            data_type=DataType.TEXT,
                            index_filterable=False,
                            index_searchable=False,
                        ),
                        Property(
                            name="doc_title",
                            data_type=DataType.TEXT,
                            index_filterable=False,
                            index_searchable=False,
                        ),
                        Property(
                            name="doc_type",
                            data_type=DataType.TEXT,
                            index_filterable=False,
                            index_searchable=False,
                        ),
                        Property(
                            name="doc_date",
                            data_type=DataType.TEXT,
                            index_filterable=False,
                            index_searchable=False,
                        ),
                        Property(
                            name="page_number",
                            data_type=DataType.INT,
                            index_filterable=False,
                            index_searchable=False,
                        ),
                        Property(
                            name="chunk_index",
                            data_type=DataType.INT,
                            index_filterable=False,
                            index_searchable=False,
                        ),
                        Property(
                            name="token_count",
                            data_type=DataType.INT,
                            index_filterable=False,
                            index_searchable=False,
                        ),
                    ],
                    vectors=Configure.Vectors.self_provided(),
                )
                logger.info("Created Weaviate collection '%s'.", self.collection_name)
        except Patient360Exception:
            raise
        except Exception as err:
            logger.error("Error ensuring Weaviate collection (%s).", type(err).__name__)
            raise Patient360Exception(
                message="Failed to initialize Weaviate collection.",
                code="VECTOR_STORE_INIT_FAILED",
                status_code=500,
            ) from err

    def _deterministic_uuid(self, chunk_id: str) -> str:
        """Generate a deterministic UUID from a chunk ID to prevent duplicates on re-ingestion."""
        return str(uuid.uuid5(_WEAVIATE_UUID_NAMESPACE, chunk_id))

    def _validate_vector(self, vector: list[float]) -> None:
        expected = settings.EMBEDDING_DIMENSIONS
        if len(vector) != expected:
            raise ValueError(
                f"Embedding vector must have {expected} dimensions, got {len(vector)}"
            )

    def upsert_chunks(self, chunks: list[DocumentChunk]) -> int:
        """
        Encodes document chunks with FastEmbed and upserts them into Weaviate with payload metadata.
        Returns the number of points upserted.
        """
        if not chunks:
            return 0

        texts = [c.content for c in chunks]
        vectors = self.embedder.embed_documents(texts)

        try:
            collection = self.client.collections.get(self.collection_name)
            upserted = 0
            for chunk, vector in zip(chunks, vectors, strict=True):
                self._validate_vector(vector)
                if not chunk.id or not str(chunk.id).strip():
                    raise ValueError("chunk id is required to store document chunks")
                meta = chunk.metadata_json or {}
                patient_id = meta.get("patient_id")
                if not patient_id or not str(patient_id).strip():
                    raise ValueError("patient_id metadata is required to store document chunks")
                properties = {
                    "chunk_id": chunk.id,
                    "document_id": chunk.document_id,
                    "patient_id": str(patient_id),
                    "page_number": chunk.page_number,
                    "chunk_index": chunk.chunk_index,
                    "content": chunk.content,
                    "raw_content": chunk.raw_content,
                    "token_count": chunk.token_count,
                    "doc_title": meta.get("doc_title", "Untitled"),
                    "doc_type": meta.get("doc_type", "patient_record"),
                    "doc_date": str(meta.get("doc_date", "")) if meta.get("doc_date") else "",
                }
                deterministic_uuid = self._deterministic_uuid(chunk.id)
                if bool(collection.data.exists(deterministic_uuid)):
                    collection.data.replace(
                        uuid=deterministic_uuid,
                        properties=properties,
                        vector=vector,
                    )
                else:
                    collection.data.insert(
                        properties=properties,
                        vector=vector,
                        uuid=deterministic_uuid,
                    )
                upserted += 1
        except (ValueError, Patient360Exception):
            raise
        except Exception as err:
            logger.error("Weaviate vector upsert failed (%s).", type(err).__name__)
            raise Patient360Exception(
                message="Weaviate vector upsert failed.",
                code="VECTOR_STORE_UNAVAILABLE",
                status_code=503,
            ) from err

        logger.info("Upserted %s vector chunks into '%s'.", upserted, self.collection_name)
        return upserted

    def search(
        self,
        query: str,
        patient_id: str,
        top_k: int = 5,
        score_threshold: float = 0.0,
    ) -> list[VectorSearchResult]:
        """
        Performs dense semantic similarity search with mandatory patient payload isolation.

        ``patient_id`` is required: an unfiltered search would return chunks from every
        patient. Callers that cannot establish a patient scope must not search at all.
        """
        if not patient_id or not str(patient_id).strip():
            raise ValueError("patient_id is required for vector search")
        if not query.strip():
            return []

        query_vector = self.embedder.embed_query(query)
        self._validate_vector(query_vector)

        try:
            collection = self.client.collections.get(self.collection_name)

            # Always enforce the server-side patient payload filter; never fall back to an
            # unfiltered collection-wide search.
            where_filter = Filter.by_property("patient_id").equal(patient_id)

            near_vector_kwargs: dict[str, Any] = {
                "near_vector": query_vector,
                "filters": where_filter,
                "limit": top_k,
                "return_metadata": MetadataQuery(distance=True),
            }
            if score_threshold > 0:
                # Cosine distance = 1 - cosine similarity; Weaviate accepts a maximum distance.
                near_vector_kwargs["distance"] = 1.0 - score_threshold

            response = collection.query.near_vector(**near_vector_kwargs)
        except (ValueError, Patient360Exception):
            raise
        except Exception as err:
            logger.error("Weaviate vector search failed (%s).", type(err).__name__)
            raise Patient360Exception(
                message="Weaviate vector search failed.",
                code="VECTOR_STORE_UNAVAILABLE",
                status_code=503,
            ) from err

        results: list[VectorSearchResult] = []
        for obj in response.objects:
            props = obj.properties or {}
            # Defense in depth: never surface a chunk whose stored patient_id differs from
            # the authorized search scope, even if a backend filter misbehaved.
            if str(props.get("patient_id", "")) != str(patient_id):
                logger.warning(
                    "Dropping Weaviate search result whose patient_id did not match the search scope."
                )
                continue
            distance = obj.metadata.distance if obj.metadata else None
            # Weaviate returns distance (0 = identical, higher = more different).
            # Convert to similarity score (1 = identical, lower = more different) for consistency.
            score = 1.0 - distance if distance is not None else 0.0
            if score_threshold > 0 and score < score_threshold:
                continue
            results.append(
                VectorSearchResult(
                    chunk_id=str(props.get("chunk_id", "")),
                    document_id=str(props.get("document_id", "")),
                    patient_id=str(props.get("patient_id", "")),
                    page_number=int(props.get("page_number", 1)) if props.get("page_number") else 1,
                    chunk_index=int(props.get("chunk_index", 0)) if props.get("chunk_index") else 0,
                    content=str(props.get("content", "")),
                    raw_content=str(props.get("raw_content", "")),
                    score=score,
                    doc_title=str(props.get("doc_title", "Untitled")),
                    doc_type=str(props.get("doc_type", "patient_record")),
                    doc_date=str(props.get("doc_date", "")) if props.get("doc_date") else None,
                )
            )

        return results

    @staticmethod
    def _raise_on_delete_failure(result: Any, resource: str) -> None:
        failed = getattr(result, "failed", 0)
        if isinstance(failed, int) and failed > 0:
            raise Patient360Exception(
                message=f"Weaviate failed to delete one or more chunks for {resource}.",
                code="VECTOR_DELETE_FAILED",
                status_code=500,
            )

    def delete_document_chunks(self, document_id: str, patient_id: str | None = None) -> None:
        """Removes all vector embeddings belonging to a specific document.

        When ``patient_id`` is supplied the delete is additionally scoped to that patient so a
        shared or spoofed document reference cannot remove another patient's chunks.
        """
        if not document_id or not str(document_id).strip():
            raise ValueError("document_id is required for vector deletion")
        if patient_id is not None and (not patient_id or not str(patient_id).strip()):
            raise ValueError("patient_id must be non-empty when provided")

        where_filter = Filter.by_property("document_id").equal(document_id)
        if patient_id is not None:
            where_filter = where_filter & Filter.by_property("patient_id").equal(patient_id)

        try:
            collection = self.client.collections.get(self.collection_name)
            result = collection.data.delete_many(where=where_filter)
            self._raise_on_delete_failure(result, "document")
        except (ValueError, Patient360Exception):
            raise
        except Exception as err:
            logger.error("Weaviate vector deletion failed (%s).", type(err).__name__)
            raise Patient360Exception(
                message="Weaviate vector deletion failed for document.",
                code="VECTOR_STORE_UNAVAILABLE",
                status_code=503,
            ) from err
        logger.info(
            "Deleted vector chunks for document '%s' from '%s'.", document_id, self.collection_name
        )

    def delete_patient_chunks(self, patient_id: str) -> None:
        """Removes all vector embeddings belonging to a specific patient dossier."""
        if not patient_id or not str(patient_id).strip():
            raise ValueError("patient_id is required for vector deletion")

        try:
            collection = self.client.collections.get(self.collection_name)
            result = collection.data.delete_many(
                where=Filter.by_property("patient_id").equal(patient_id)
            )
            self._raise_on_delete_failure(result, "patient")
        except (ValueError, Patient360Exception):
            raise
        except Exception as err:
            logger.error("Weaviate vector deletion failed (%s).", type(err).__name__)
            raise Patient360Exception(
                message="Weaviate vector deletion failed for patient.",
                code="VECTOR_STORE_UNAVAILABLE",
                status_code=503,
            ) from err
        logger.info(
            "Deleted vector chunks for patient '%s' from '%s'.", patient_id, self.collection_name
        )

    def get_collection_stats(self) -> dict[str, Any]:
        """Returns statistics on the vector store collection."""
        try:
            collection = self.client.collections.get(self.collection_name)
            info = collection.aggregate.over_all(total_count=True)
            total_count = int(getattr(info, "total_count", 0) or 0)
            return {
                "collection_name": self.collection_name,
                "status": "UP",
                "vectors_count": total_count,
                "indexed_vectors_count": total_count,
                "dimensions": self.embedder.dimensions,
                "is_embedded": self.is_embedded,
            }
        except Exception as err:
            logger.warning("Failed to get Weaviate collection stats (%s).", type(err).__name__)
            return {
                "collection_name": self.collection_name,
                "status": "DOWN",
                "error": type(err).__name__,
            }


def get_weaviate_vector_store() -> WeaviateVectorStore:
    """Dependency helper returning singleton Weaviate vector store instance."""
    return WeaviateVectorStore.get_instance()
