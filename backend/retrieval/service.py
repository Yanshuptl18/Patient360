"""Hybrid retrieval service orchestrating dense vector search, sparse BM25, and RRF."""

import logging
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.core.config import settings
from backend.core.exceptions import Patient360Exception
from backend.models.chunk import DocumentChunk
from backend.models.document import Document
from backend.retrieval.bm25 import (
    BM25Document,
    PatientBM25Registry,
    get_bm25_registry,
)
from backend.retrieval.reranker import CrossEncoderReranker, get_reranker
from backend.retrieval.rrf import (
    DEFAULT_RRF_K,
    HybridSearchResult,
    reciprocal_rank_fusion,
)
from backend.vector.weaviate_store import WeaviateVectorStore, get_weaviate_vector_store

logger = logging.getLogger(__name__)


class HybridRetrievalService:
    """Combines Weaviate dense vector search, sparse BM25, and optional Cross-Encoder reranking."""

    def __init__(
        self,
        vector_store: WeaviateVectorStore | None = None,
        bm25_registry: PatientBM25Registry | None = None,
        reranker: CrossEncoderReranker | None = None,
    ) -> None:
        if vector_store is None and not settings.is_testing:
            vector_store = get_weaviate_vector_store()
        self.vector_store = vector_store
        self.bm25_registry = bm25_registry or get_bm25_registry()
        self.reranker = reranker or get_reranker()

    def sync_patient_bm25_from_db(self, db: Session, patient_id: str) -> None:
        """Hydrates or warms up the in-memory BM25 index from persistent database chunks."""
        chunks = (
            db.query(DocumentChunk, Document)
            .join(Document, DocumentChunk.document_id == Document.id)
            .filter(Document.patient_id == patient_id, Document.is_deleted.is_(False))
            .all()
        )
        if not chunks:
            return

        bm25_docs = [
            BM25Document(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                patient_id=patient_id,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                raw_content=chunk.raw_content,
                doc_title=doc.title,
                doc_type=doc.doc_type,
                doc_date=str(doc.doc_date) if doc.doc_date else None,
            )
            for chunk, doc in chunks
        ]
        self.bm25_registry.get_index_for_patient(patient_id).index_documents(bm25_docs)
        logger.info(
            f"Warmed in-memory BM25 index for patient '{patient_id}' with {len(bm25_docs)} chunks."
        )

    def revalidate_chunks(
        self,
        db: Session,
        patient_id: str,
        results: list[HybridSearchResult],
    ) -> list[HybridSearchResult]:
        """Drops candidates that are no longer live, patient-owned SQL chunks.

        Weaviate and BM25 cleanup is best-effort, so a soft-deleted or reassigned document can
        still be returned by the indexes. Re-checking each ``(chunk_id, document_id)`` pair
        against ``document_chunks``/``documents`` guarantees that only current, non-deleted,
        correctly-attributed evidence reaches prompt assembly and citation extraction.
        """
        if not results:
            return []

        chunk_ids = [result.chunk_id for result in results]
        try:
            rows = (
                db.query(DocumentChunk.id, DocumentChunk.document_id)
                .join(Document, DocumentChunk.document_id == Document.id)
                .filter(
                    DocumentChunk.id.in_(chunk_ids),
                    Document.patient_id == patient_id,
                    Document.is_deleted.is_(False),
                )
                .all()
            )
        except SQLAlchemyError as exc:
            # Fail closed: never assemble a prompt from candidates whose provenance cannot be
            # verified. The caller will abstain rather than cite potentially deleted content.
            logger.error(
                "Chunk revalidation failed (%s); dropping all %d candidate(s).",
                type(exc).__name__,
                len(results),
            )
            try:
                db.rollback()
            except SQLAlchemyError:
                pass
            return []

        valid_pairs = {(row[0], row[1]) for row in rows}
        revalidated = [
            result for result in results if (result.chunk_id, result.document_id) in valid_pairs
        ]
        dropped = len(results) - len(revalidated)
        if dropped:
            logger.warning(
                "Revalidation dropped %d retrieved chunk(s) that were deleted, reassigned, "
                "or no longer exist in SQL for patient '%s'.",
                dropped,
                patient_id,
            )
        return revalidated

    def search(
        self,
        query: str,
        patient_id: str,
        top_k: int = 5,
        dense_candidates_k: int = 20,
        sparse_candidates_k: int = 20,
        rrf_k: int = DEFAULT_RRF_K,
        db: Session | None = None,
    ) -> tuple[list[HybridSearchResult], dict[str, Any]]:
        """
        Executes hybrid retrieval:
        1. Dense retrieval via Weaviate (top 20)
        2. Sparse retrieval via BM25 (top 20)
        3. Reciprocal Rank Fusion merge (top K)
        Returns:
            Tuple of (list[HybridSearchResult], metadata_dict)
        """
        # Ensure BM25 index is populated if DB session is available
        bm25_index = self.bm25_registry.get_index_for_patient(patient_id)
        if bm25_index.total_docs == 0 and db is not None:
            self.sync_patient_bm25_from_db(db, patient_id)

        # 1. Dense retrieval
        if self.vector_store is not None:
            dense_results = self.vector_store.search(
                query=query,
                patient_id=patient_id,
                top_k=dense_candidates_k,
            )
        else:
            dense_results = []

        # 2. Sparse retrieval
        sparse_results = bm25_index.search(
            query=query,
            top_k=sparse_candidates_k,
        )

        # 3. Reciprocal Rank Fusion
        enable_rerank = self.reranker.enabled
        rrf_top_k = settings.RERANKER_TOP_N if enable_rerank else top_k

        hybrid_results = reciprocal_rank_fusion(
            dense_results=dense_results,
            sparse_results=sparse_results,
            k=rrf_k,
            top_k=rrf_top_k,
        )

        # Revalidate merged candidates against authoritative SQL state before any prompt or
        # citation sees them. Without a session we cannot prove provenance, so fail closed.
        if db is None:
            if hybrid_results:
                logger.warning(
                    "Hybrid retrieval called without a DB session; refusing %d unvalidated "
                    "chunk(s).",
                    len(hybrid_results),
                )
            hybrid_results = []
        else:
            hybrid_results = self.revalidate_chunks(db, patient_id, hybrid_results)

        rerank_latency_ms = 0
        rerank_applied = False
        final_results = hybrid_results

        # 4. Optional Cross-Encoder Reranking
        if enable_rerank and hybrid_results:
            final_results, rerank_latency_ms = self.reranker.rerank(
                query=query,
                candidates=hybrid_results,
                top_k=top_k,
            )
            rerank_applied = True
        else:
            final_results = hybrid_results[:top_k]

        metadata = {
            "dense_candidates_count": len(dense_results),
            "sparse_candidates_count": len(sparse_results),
            "merged_candidates_count": len(final_results),
            "rrf_k": rrf_k,
            "rerank_applied": rerank_applied,
            "rerank_latency_ms": rerank_latency_ms,
        }

        return final_results, metadata


_retrieval_service: HybridRetrievalService | None = None


def get_hybrid_retrieval_service() -> HybridRetrievalService:
    """Returns singleton HybridRetrievalService instance."""
    global _retrieval_service
    if _retrieval_service is None:
        try:
            _retrieval_service = HybridRetrievalService()
        except Patient360Exception:
            if not (settings.is_testing or settings.ALLOW_DEV_FALLBACKS):
                raise
            # Testing/dev fallback without injected client: create service without vector store.
            # Callers must inject a vector store or handle the absence.
            _retrieval_service = HybridRetrievalService(vector_store=None)
    return _retrieval_service
