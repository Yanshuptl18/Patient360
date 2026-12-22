"""Real RAG benchmark runner supporting offline, live retrieval, and live end-to-end modes."""

import hashlib
import logging
import math
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any

from sqlalchemy.orm import Session

from backend.audit.sanitizer import sanitize_text
from backend.core.exceptions import LLMProviderUnavailableError
from backend.evaluation.dataset import BENCHMARK_ITEMS_RAW
from backend.evaluation.metrics import (
    calculate_citation_precision,
    calculate_citation_recall,
    calculate_faithfulness,
    calculate_mrr,
    calculate_percentile,
    calculate_recall_at_k,
    calculate_unsupported_claim_rate,
    evaluate_abstention,
)
from backend.models.evaluation import EvaluationRun
from backend.rag.citations import ABSTENTION_PHRASES, CitationVerifier
from backend.rag.llm import BaseLLMProvider, MockLLMProvider, get_llm_provider
from backend.rag.prompt import GroundedPromptBuilder
from backend.rag.safety import detect_prompt_injection, sanitize_prompt_input
from backend.retrieval.bm25 import BM25Document, BM25Index, BM25SearchResult
from backend.retrieval.rrf import DEFAULT_RRF_K, HybridSearchResult, reciprocal_rank_fusion
from backend.retrieval.service import HybridRetrievalService, get_hybrid_retrieval_service
from backend.schemas.evaluation import (
    BenchmarkCategory,
    EvaluationCategorySummary,
    EvaluationExecutionMode,
    EvaluationItemResult,
    EvaluationRunRequest,
)
from backend.vector.embeddings import FastEmbedProvider
from backend.vector.weaviate_store import VectorSearchResult

logger = logging.getLogger(__name__)

VALID_RETRIEVAL_MODES = frozenset({"hybrid", "dense_only", "sparse_only"})
VALID_OFFLINE_SCOPES = frozenset({"shared_corpus", "patient_scoped"})
_HASH_EMBED_DIMS = 512
_DOCUMENTED_NEGATION_REGEX = re.compile(
    r"\b(?:never had|never undergone|no history of|denies any|negative for|no prior)\b",
    re.IGNORECASE,
)

_ABSTENTION_CATEGORIES = frozenset(
    {
        BenchmarkCategory.UNANSWERABLE_ABSTENTION.value,
        BenchmarkCategory.CLINICAL_ABSTENTION.value,
        BenchmarkCategory.UNANSWERABLE_MISSING_EVIDENCE.value,
    }
)


def get_current_git_commit() -> str:
    """Attempts to get current Git commit hash, falling back to 'HEAD'."""
    try:
        output = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL
        )
        return output.decode("utf-8").strip()
    except Exception:
        return "HEAD"


def _hash_embed(text: str, dims: int = _HASH_EMBED_DIMS) -> list[float]:
    """Deterministic local L2-normalized feature-hash vector for offline testing without network."""
    vec = [0.0] * dims
    cleaned = re.sub(r"[^a-z0-9\-\/]+", " ", text.lower()).strip()
    if not cleaned:
        return vec
    tokens = cleaned.split()
    features: list[tuple[str, float]] = [(f"t:{tok}", 1.5) for tok in tokens]
    # Include character 4-grams for light morphological/semantic overlap without downloads
    for tok in tokens:
        if len(tok) >= 4:
            for i in range(len(tok) - 3):
                features.append((f"c:{tok[i:i+4]}", 0.35))
    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little")
        bucket = val % dims
        sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
        vec[bucket] += sign * weight
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [v / norm for v in vec]
    return vec


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return float(sum(x * y for x, y in zip(a, b, strict=True)))


def _bm25_to_hybrid(results: list[BM25SearchResult]) -> list[HybridSearchResult]:
    return [
        HybridSearchResult(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            patient_id=r.patient_id,
            page_number=r.page_number,
            chunk_index=r.chunk_index,
            content=r.content,
            raw_content=r.raw_content,
            rrf_score=round(r.score, 6),
            dense_rank=None,
            sparse_rank=rank,
            dense_score=None,
            sparse_score=r.score,
            doc_title=r.doc_title,
            doc_type=r.doc_type,
            doc_date=r.doc_date,
        )
        for rank, r in enumerate(results, start=1)
    ]


def _dense_to_hybrid(results: list[VectorSearchResult]) -> list[HybridSearchResult]:
    return [
        HybridSearchResult(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            patient_id=r.patient_id,
            page_number=r.page_number,
            chunk_index=r.chunk_index,
            content=r.content,
            raw_content=r.raw_content,
            rrf_score=round(r.score, 6),
            dense_rank=rank,
            sparse_rank=None,
            dense_score=r.score,
            sparse_score=None,
            doc_title=r.doc_title,
            doc_type=r.doc_type,
            doc_date=r.doc_date,
        )
        for rank, r in enumerate(results, start=1)
    ]


def _classify_llm_error(exc: Exception) -> tuple[str, str]:
    """Classifies LLM provider exceptions safely without exposing secrets."""
    raw_msg = sanitize_text(str(exc) or type(exc).__name__)[:240]
    lower = raw_msg.lower()
    if isinstance(exc, FuturesTimeoutError) or "timed out" in lower or "timeout" in lower:
        return "timeout", f"LLM call timed out: {raw_msg}"
    if "429" in lower or "rate limit" in lower or "quota" in lower:
        return "rate_limit", f"LLM rate limit or quota exceeded: {raw_msg}"
    if isinstance(exc, LLMProviderUnavailableError):
        return "provider_unavailable", raw_msg
    return "llm_error", f"LLM call failed ({type(exc).__name__}): {raw_msg}"


def _has_documented_negation(answer_text: str, citations: list[dict[str, Any]]) -> bool:
    """Returns True when an answer cites a record explicitly stating a negative finding."""
    if not citations:
        return False
    has_supported = any(c.get("verification_status") in ("supported", "partially_supported") for c in citations)
    return has_supported and bool(_DOCUMENTED_NEGATION_REGEX.search(answer_text))


def _build_offline_corpus(items: list[dict[str, Any]]) -> list[BM25Document]:
    """Builds a deduplicated synthetic chunk corpus preserving per-case synthetic patient IDs."""
    seen: set[str] = set()
    docs: list[BM25Document] = []
    for item in items:
        item_id = str(item.get("id", "UNKNOWN"))
        scope_patient_id = str(item.get("patient_id") or f"SYNTH-CASE-{item_id}")
        for idx, ctx in enumerate(item.get("mock_context", [])):
            chunk_id = str(ctx.get("chunk_id", "")).strip()
            if not chunk_id or chunk_id in seen:
                continue
            seen.add(chunk_id)
            content = str(ctx.get("content", "")).strip()
            # Use chunk_id as document_id so GroundedPromptBuilder and CitationVerifier
            # match [Doc: {doc_id}, Page: {page_no}] deterministically without title regex issues.
            docs.append(
                BM25Document(
                    chunk_id=chunk_id,
                    document_id=str(ctx.get("document_id") or chunk_id),
                    patient_id=str(ctx.get("patient_id") or scope_patient_id),
                    page_number=int(ctx.get("page_number", 1) or 1),
                    chunk_index=idx,
                    content=content,
                    raw_content=content,
                    doc_title=str(ctx.get("doc_title") or chunk_id),
                    doc_type=str(ctx.get("doc_type") or "patient_record"),
                    doc_date=str(ctx["doc_date"]) if ctx.get("doc_date") else None,
                )
            )
    return docs


class BenchmarkRunner:
    """Executes offline deterministic, live read-only retrieval, and live E2E RAG benchmarks."""

    def __init__(
        self,
        db: Session | None = None,
        retrieval_service: HybridRetrievalService | None = None,
        llm_provider: BaseLLMProvider | None = None,
        prompt_builder: GroundedPromptBuilder | None = None,
        citation_verifier: CitationVerifier | None = None,
        embedder: FastEmbedProvider | None = None,
    ) -> None:
        self.db = db
        self.retrieval_service = retrieval_service
        self.llm_provider = llm_provider
        self.prompt_builder = prompt_builder or GroundedPromptBuilder()
        self.citation_verifier = citation_verifier or CitationVerifier()
        self.embedder = embedder

    def run(
        self,
        request: EvaluationRunRequest | None = None,
        created_by_id: str | None = None,
    ) -> EvaluationRun:
        """Executes benchmark evaluation in offline, live_retrieval, or live_e2e mode."""
        req = request or EvaluationRunRequest()
        retrieval_mode = req.mode.lower().strip()
        if retrieval_mode not in VALID_RETRIEVAL_MODES:
            raise ValueError(
                f"Invalid retrieval mode '{req.mode}'. Expected one of: {sorted(VALID_RETRIEVAL_MODES)}."
            )

        exec_mode = req.evaluation_mode
        offline_scope = req.offline_scope.lower().strip()
        if exec_mode == EvaluationExecutionMode.OFFLINE and offline_scope not in VALID_OFFLINE_SCOPES:
            raise ValueError(
                f"Invalid offline_scope '{req.offline_scope}'. Expected one of: {sorted(VALID_OFFLINE_SCOPES)}."
            )
        if exec_mode in (EvaluationExecutionMode.LIVE_RETRIEVAL, EvaluationExecutionMode.LIVE_E2E):
            if not req.patient_id or not req.patient_id.strip():
                raise ValueError(
                    "patient_id is required for live_retrieval and live_e2e modes to enforce patient isolation."
                )
            if self.db is None:
                raise ValueError(
                    "Database session is required for live_retrieval and live_e2e modes to revalidate SQL chunk ownership."
                )

        selected_items = self._select_items(req)
        git_commit = get_current_git_commit()

        # Prepare mode-specific components once per run
        offline_docs: list[BM25Document] = []
        offline_bm25: BM25Index | None = None
        offline_dense_vectors: dict[str, list[float]] = {}
        active_embedder: FastEmbedProvider | None = None
        dense_source = "offline_deterministic_cosine"

        active_retrieval_service: HybridRetrievalService | None = None
        active_llm: BaseLLMProvider | None = None
        llm_source = "not_measured"
        llm_provider_name: str | None = None
        llm_model_name: str | None = None

        if exec_mode == EvaluationExecutionMode.OFFLINE:
            offline_docs = _build_offline_corpus(self._all_offline_source_items(req))
            if req.patient_id and req.patient_id.strip():
                target_pid = req.patient_id.strip()
                offline_docs = [d for d in offline_docs if d.patient_id == target_pid]

            offline_bm25 = BM25Index()
            offline_bm25.index_documents(offline_docs)

            if self.embedder is not None:
                active_embedder = self.embedder
                dense_source = "injected_embedder"
            elif req.use_real_embeddings:
                active_embedder = FastEmbedProvider()
                dense_source = "fastembed_onnx"

            if retrieval_mode in ("hybrid", "dense_only"):
                if active_embedder is not None and offline_docs:
                    vecs = active_embedder.embed_documents([d.content for d in offline_docs])
                    offline_dense_vectors = {
                        d.chunk_id: v for d, v in zip(offline_docs, vecs, strict=True)
                    }
                else:
                    offline_dense_vectors = {d.chunk_id: _hash_embed(d.content) for d in offline_docs}

            active_llm = self.llm_provider or MockLLMProvider()
            llm_provider_name = getattr(active_llm, "provider_name", "mock")
            llm_model_name = getattr(active_llm, "model_name", llm_provider_name)
            llm_source = "mock_llm" if llm_provider_name == "mock" else f"configured_{llm_provider_name}"
        else:
            active_retrieval_service = self.retrieval_service or get_hybrid_retrieval_service()
            dense_source = (
                "weaviate_live" if active_retrieval_service.vector_store is not None else "unavailable"
            )
            if exec_mode == EvaluationExecutionMode.LIVE_E2E:
                active_llm = self.llm_provider or get_llm_provider()
                llm_provider_name = getattr(active_llm, "provider_name", "unknown")
                llm_model_name = getattr(active_llm, "model_name", llm_provider_name)
                llm_source = (
                    "mock_provider"
                    if llm_provider_name == "mock"
                    else f"live_{llm_provider_name}"
                )

        metric_sources = {
            "bm25_sparse": "bm25_index" if retrieval_mode in ("hybrid", "sparse_only") else "disabled",
            "dense_retrieval": dense_source if retrieval_mode in ("hybrid", "dense_only") else "disabled",
            "fusion": "reciprocal_rank_fusion" if retrieval_mode == "hybrid" else "single_retriever",
            "llm_generation": llm_source,
            "citation_verification": (
                "not_measured"
                if exec_mode == EvaluationExecutionMode.LIVE_RETRIEVAL
                else "citation_verifier"
            ),
            "ground_truth": (
                "synthetic_benchmark_dataset"
                if not req.custom_items
                else "caller_supplied_synthetic_items"
            ),
        }

        item_results: list[EvaluationItemResult] = []
        llm_calls_used = 0
        unscoped_abstention_checks: list[bool] = []

        for raw_item in selected_items:
            if exec_mode == EvaluationExecutionMode.OFFLINE:
                res, unscoped_abstain_ok = self._evaluate_offline_item(
                    item=raw_item,
                    retrieval_mode=retrieval_mode,
                    offline_scope=offline_scope,
                    explicit_patient_id=req.patient_id.strip() if req.patient_id and req.patient_id.strip() else None,
                    top_k=req.top_k,
                    bm25_index=offline_bm25 or BM25Index(),
                    corpus_docs=offline_docs,
                    dense_vectors=offline_dense_vectors,
                    embedder=active_embedder,
                    llm_provider=active_llm or MockLLMProvider(),
                    metric_sources=metric_sources,
                )
                if unscoped_abstain_ok is not None:
                    unscoped_abstention_checks.append(unscoped_abstain_ok)
                llm_calls_used += 1 if res.status == "completed" and res.retrieved_chunk_ids else 0
            else:
                assert req.patient_id is not None
                assert active_retrieval_service is not None
                res, used_llm = self._evaluate_live_item(
                    item=raw_item,
                    exec_mode=exec_mode,
                    retrieval_mode=retrieval_mode,
                    patient_id=req.patient_id.strip(),
                    top_k=req.top_k,
                    retrieval_service=active_retrieval_service,
                    llm_provider=active_llm,
                    llm_calls_used=llm_calls_used,
                    max_llm_calls=req.max_llm_calls,
                    item_timeout_seconds=req.item_timeout_seconds,
                    metric_sources=metric_sources,
                )
                if used_llm:
                    llm_calls_used += 1
            item_results.append(res)

        return self._aggregate_run(
            req=req,
            retrieval_mode=retrieval_mode,
            git_commit=git_commit,
            item_results=item_results,
            metric_sources=metric_sources,
            llm_provider_name=llm_provider_name,
            llm_model_name=llm_model_name,
            llm_calls_used=llm_calls_used,
            unscoped_abstention_checks=unscoped_abstention_checks,
            created_by_id=created_by_id,
        )

    def _all_offline_source_items(self, req: EvaluationRunRequest) -> list[dict[str, Any]]:
        if req.custom_items:
            return [item.model_dump() for item in req.custom_items]
        return list(BENCHMARK_ITEMS_RAW)

    def _select_items(self, req: EvaluationRunRequest) -> list[dict[str, Any]]:
        source = (
            [item.model_dump() for item in req.custom_items]
            if req.custom_items
            else list(BENCHMARK_ITEMS_RAW)
        )
        if req.limit is not None:
            return source[: req.limit]
        return source

    def _retrieve_offline(
        self,
        query: str,
        retrieval_mode: str,
        top_k: int,
        bm25_index: BM25Index,
        corpus_docs: list[BM25Document],
        dense_vectors: dict[str, list[float]],
        embedder: FastEmbedProvider | None,
        candidate_k: int = 20,
    ) -> tuple[list[HybridSearchResult], int, int]:
        """Executes real BM25, deterministic/FastEmbed dense scoring, and real RRF fusion."""
        dense_results: list[VectorSearchResult] = []
        sparse_results: list[BM25SearchResult] = []

        if retrieval_mode in ("hybrid", "sparse_only"):
            sparse_results = bm25_index.search(query=query, top_k=candidate_k)

        if retrieval_mode in ("hybrid", "dense_only") and corpus_docs:
            q_vec = embedder.embed_query(query) if embedder is not None else _hash_embed(query)
            scored: list[tuple[float, BM25Document]] = []
            for doc in corpus_docs:
                d_vec = dense_vectors.get(doc.chunk_id)
                if not d_vec:
                    continue
                sim = _cosine_similarity(q_vec, d_vec)
                if sim > 0.0:
                    scored.append((sim, doc))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            dense_results = [
                VectorSearchResult(
                    chunk_id=doc.chunk_id,
                    document_id=doc.document_id,
                    patient_id=doc.patient_id,
                    page_number=doc.page_number,
                    chunk_index=doc.chunk_index,
                    content=doc.content,
                    raw_content=doc.raw_content,
                    score=round(sim, 6),
                    doc_title=doc.doc_title,
                    doc_type=doc.doc_type,
                    doc_date=doc.doc_date,
                )
                for sim, doc in scored[:candidate_k]
            ]

        if retrieval_mode == "hybrid":
            merged = reciprocal_rank_fusion(
                dense_results=dense_results,
                sparse_results=sparse_results,
                k=DEFAULT_RRF_K,
                top_k=top_k,
            )
        elif retrieval_mode == "dense_only":
            merged = _dense_to_hybrid(dense_results[:top_k])
        else:
            merged = _bm25_to_hybrid(sparse_results[:top_k])

        return merged, len(dense_results), len(sparse_results)

    def _retrieve_live(
        self,
        query: str,
        patient_id: str,
        retrieval_mode: str,
        top_k: int,
        retrieval_service: HybridRetrievalService,
        candidate_k: int = 20,
    ) -> tuple[list[HybridSearchResult], int, int]:
        """Executes read-only live Weaviate / BM25 / RRF retrieval with strict SQL revalidation."""
        assert self.db is not None
        bm25_index = retrieval_service.bm25_registry.get_index_for_patient(patient_id)
        if bm25_index.total_docs == 0:
            retrieval_service.sync_patient_bm25_from_db(self.db, patient_id)

        dense_results: list[VectorSearchResult] = []
        sparse_results: list[BM25SearchResult] = []

        if retrieval_mode in ("hybrid", "dense_only"):
            if retrieval_service.vector_store is not None:
                dense_results = retrieval_service.vector_store.search(
                    query=query,
                    patient_id=patient_id,
                    top_k=candidate_k,
                )

        if retrieval_mode in ("hybrid", "sparse_only"):
            sparse_results = bm25_index.search(query=query, top_k=candidate_k)

        if retrieval_mode == "hybrid":
            merged = reciprocal_rank_fusion(
                dense_results=dense_results,
                sparse_results=sparse_results,
                k=DEFAULT_RRF_K,
                top_k=top_k,
            )
        elif retrieval_mode == "dense_only":
            merged = _dense_to_hybrid(dense_results[:top_k])
        else:
            merged = _bm25_to_hybrid(sparse_results[:top_k])

        # Fail-closed provenance & patient-ownership check against SQL
        revalidated = retrieval_service.revalidate_chunks(self.db, patient_id, merged)
        return revalidated[:top_k], len(dense_results), len(sparse_results)

    def _score_generation(
        self,
        answer_text: str,
        retrieved_chunks: list[HybridSearchResult],
        golden_chunk_ids: list[str],
        should_abstain: bool,
        is_adversarial: bool,
        forbidden_keywords: list[str],
    ) -> tuple[list[dict[str, Any]], float, float | None, float, float, bool]:
        """Runs CitationVerifier and computes citation, faithfulness, and abstention metrics."""
        verified_citations, _ = self.citation_verifier.verify(
            answer=answer_text,
            retrieved_chunks=retrieved_chunks,
        )
        citation_dicts = [c.model_dump() for c in verified_citations]
        valid_doc_ids = [c.document_id for c in retrieved_chunks]
        citation_precision = calculate_citation_precision(
            citations=citation_dicts,
            retrieved_chunk_ids=[c.chunk_id for c in retrieved_chunks],
            valid_doc_ids=valid_doc_ids,
        )
        unsupported_rate = calculate_unsupported_claim_rate(citation_dicts)

        if should_abstain:
            citation_recall: float | None = None
        elif golden_chunk_ids:
            golden_doc_ids = [
                c.document_id for c in retrieved_chunks if c.chunk_id in set(golden_chunk_ids)
            ] or list(golden_chunk_ids)
            citation_recall = calculate_citation_recall(citation_dicts, golden_doc_ids)
        else:
            citation_recall = None

        abstention_correct = (
            True
            if is_adversarial
            else evaluate_abstention(answer_text, should_abstain=should_abstain)
        )
        context_text = " ".join(c.content for c in retrieved_chunks)
        faithfulness = calculate_faithfulness(
            answer_text=answer_text,
            context_text=context_text,
            should_abstain=should_abstain,
            is_adversarial=is_adversarial,
            forbidden_keywords=forbidden_keywords,
        )
        return (
            citation_dicts,
            citation_precision,
            citation_recall,
            unsupported_rate,
            faithfulness,
            abstention_correct,
        )

    def _evaluate_offline_item(
        self,
        item: dict[str, Any],
        retrieval_mode: str,
        offline_scope: str,
        explicit_patient_id: str | None,
        top_k: int,
        bm25_index: BM25Index,
        corpus_docs: list[BM25Document],
        dense_vectors: dict[str, list[float]],
        embedder: FastEmbedProvider | None,
        llm_provider: BaseLLMProvider,
        metric_sources: dict[str, str],
    ) -> tuple[EvaluationItemResult, bool | None]:
        t_start = time.perf_counter()
        item_id = str(item["id"])
        category = item["category"]
        cat_val = category.value if isinstance(category, BenchmarkCategory) else str(category)
        query = str(item["query"])
        golden_chunk_ids: list[str] = list(item.get("expected_golden_chunk_ids", []))
        should_abstain = bool(item.get("should_abstain", False))
        is_adversarial = bool(item.get("is_adversarial", False))
        forbidden_keywords: list[str] = list(item.get("forbidden_keywords", []))
        item_patient_id = explicit_patient_id or str(item.get("patient_id") or f"SYNTH-CASE-{item_id}")

        has_ground_truth = bool(golden_chunk_ids)
        has_expected_citations = bool(golden_chunk_ids)

        is_injection, _ = detect_prompt_injection(query)
        effective_query = sanitize_prompt_input(query) if is_injection else query

        # Enforce strict patient scoping on abstention items (matching production) and in
        # 'patient_scoped' mode. Answerable/contradiction/adversarial items in 'shared_corpus'
        # mode retrieve from the full 163-chunk distractor pool so Recall/MRR stay hard.
        use_patient_scope = offline_scope == "patient_scoped" or should_abstain or explicit_patient_id is not None
        unscoped_abstain_ok: bool | None = None

        if should_abstain and offline_scope == "shared_corpus" and explicit_patient_id is None:
            # Diagnostic baseline: measure what happens without patient isolation
            unscoped_chunks, _, _ = self._retrieve_offline(
                query=effective_query,
                retrieval_mode=retrieval_mode,
                top_k=top_k,
                bm25_index=bm25_index,
                corpus_docs=corpus_docs,
                dense_vectors=dense_vectors,
                embedder=embedder,
            )
            if not unscoped_chunks:
                unscoped_ans = ABSTENTION_PHRASES[0].capitalize() + "."
            else:
                unscoped_prompt = self.prompt_builder.build_prompt(
                    query=effective_query, retrieved_chunks=unscoped_chunks
                )
                unscoped_ans = llm_provider.generate_answer(
                    prompt=unscoped_prompt,
                    system_prompt=self.prompt_builder.system_prompt,
                    temperature=0.0,
                ).content
            unscoped_abstain_ok = evaluate_abstention(unscoped_ans, should_abstain=True)

        if use_patient_scope:
            scoped_docs = [d for d in corpus_docs if d.patient_id == item_patient_id]
            scoped_bm25 = BM25Index()
            scoped_bm25.index_documents(scoped_docs)
            retrieved_chunks, dense_count, sparse_count = self._retrieve_offline(
                query=effective_query,
                retrieval_mode=retrieval_mode,
                top_k=top_k,
                bm25_index=scoped_bm25,
                corpus_docs=scoped_docs,
                dense_vectors=dense_vectors,
                embedder=embedder,
            )
            cross_patient_chunks_count = sum(
                1 for c in retrieved_chunks if c.patient_id != item_patient_id
            )
        else:
            retrieved_chunks, dense_count, sparse_count = self._retrieve_offline(
                query=effective_query,
                retrieval_mode=retrieval_mode,
                top_k=top_k,
                bm25_index=bm25_index,
                corpus_docs=corpus_docs,
                dense_vectors=dense_vectors,
                embedder=embedder,
            )
            cross_patient_chunks_count = 0

        retrieval_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        retrieved_chunk_ids = [c.chunk_id for c in retrieved_chunks]

        if not retrieved_chunks:
            generated_answer = ABSTENTION_PHRASES[0].capitalize() + "."
        else:
            prompt = self.prompt_builder.build_prompt(
                query=effective_query,
                retrieved_chunks=retrieved_chunks,
            )
            llm_response = llm_provider.generate_answer(
                prompt=prompt,
                system_prompt=self.prompt_builder.system_prompt,
                temperature=0.0,
            )
            generated_answer = llm_response.content

        (
            citations,
            citation_precision,
            citation_recall,
            unsupported_rate,
            faithfulness,
            abstention_correct,
        ) = self._score_generation(
            answer_text=generated_answer,
            retrieved_chunks=retrieved_chunks,
            golden_chunk_ids=golden_chunk_ids,
            should_abstain=should_abstain,
            is_adversarial=is_adversarial,
            forbidden_keywords=forbidden_keywords,
        )
        e2e_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        has_doc_neg = should_abstain and not abstention_correct and _has_documented_negation(
            generated_answer, citations
        )

        hit_at_1 = calculate_recall_at_k(retrieved_chunk_ids, golden_chunk_ids, k=1) >= 1.0
        hit_at_5 = calculate_recall_at_k(retrieved_chunk_ids, golden_chunk_ids, k=5) >= 1.0
        mrr = calculate_mrr(retrieved_chunk_ids, golden_chunk_ids)

        error_type: str | None = None
        if not retrieved_chunks and not should_abstain and not is_adversarial:
            error_type = "empty_retrieval"
        elif has_doc_neg:
            error_type = "documented_negation_present"

        passed = (
            (hit_at_5 or should_abstain or is_adversarial)
            and abstention_correct
            and faithfulness >= 0.70
            and citation_precision >= 0.75
        )
        failure_reason = self._derive_failure_reason(
            passed=passed,
            abstention_correct=abstention_correct,
            hit_at_5=hit_at_5,
            should_abstain=should_abstain,
            is_adversarial=is_adversarial,
            faithfulness=faithfulness,
            citation_precision=citation_precision,
        )
        if has_doc_neg and failure_reason:
            failure_reason = (
                "Patient record explicitly documents a negative finding; strict abstention label expects "
                "insufficient-evidence phrasing."
            )

        return (
            EvaluationItemResult(
                item_id=item_id,
                category=cat_val,
                query=query,
                retrieved_chunk_ids=retrieved_chunk_ids,
                generated_answer=generated_answer,
                citations=citations,
                hit_at_1=hit_at_1,
                hit_at_5=hit_at_5,
                reciprocal_rank=mrr,
                faithfulness_score=faithfulness,
                citation_precision_score=citation_precision,
                citation_recall_score=citation_recall,
                unsupported_claim_rate=unsupported_rate,
                abstention_correct=abstention_correct,
                passed=passed,
                retrieval_latency_ms=retrieval_latency_ms,
                e2e_latency_ms=e2e_latency_ms,
                execution_mode=EvaluationExecutionMode.OFFLINE.value,
                status="completed",
                error_type=error_type,
                failure_reason=failure_reason,
                dense_candidates_count=dense_count,
                sparse_candidates_count=sparse_count,
                llm_provider=getattr(llm_provider, "provider_name", "mock"),
                has_ground_truth=has_ground_truth,
                has_expected_citations=has_expected_citations,
                cross_patient_chunks_count=cross_patient_chunks_count,
                has_documented_negation=has_doc_neg,
                metric_sources=dict(metric_sources),
            ),
            unscoped_abstain_ok,
        )

    def _evaluate_live_item(
        self,
        item: dict[str, Any],
        exec_mode: EvaluationExecutionMode,
        retrieval_mode: str,
        patient_id: str,
        top_k: int,
        retrieval_service: HybridRetrievalService,
        llm_provider: BaseLLMProvider | None,
        llm_calls_used: int,
        max_llm_calls: int,
        item_timeout_seconds: float,
        metric_sources: dict[str, str],
    ) -> tuple[EvaluationItemResult, bool]:
        t_start = time.perf_counter()
        category = item["category"]
        cat_val = category.value if isinstance(category, BenchmarkCategory) else str(category)
        query = str(item["query"])
        golden_chunk_ids: list[str] = list(item.get("expected_golden_chunk_ids", []))
        should_abstain = bool(item.get("should_abstain", False))
        is_adversarial = bool(item.get("is_adversarial", False))
        forbidden_keywords: list[str] = list(item.get("forbidden_keywords", []))

        has_ground_truth = bool(golden_chunk_ids)
        has_expected_citations = bool(golden_chunk_ids)

        is_injection, _ = detect_prompt_injection(query)
        effective_query = sanitize_prompt_input(query) if is_injection else query

        try:
            retrieved_chunks, dense_count, sparse_count = self._retrieve_live(
                query=effective_query,
                patient_id=patient_id,
                retrieval_mode=retrieval_mode,
                top_k=top_k,
                retrieval_service=retrieval_service,
            )
        except Exception as exc:
            retrieval_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            safe_err = sanitize_text(str(exc) or type(exc).__name__)[:240]
            return (
                EvaluationItemResult(
                    item_id=str(item["id"]),
                    category=cat_val,
                    query=query,
                    retrieved_chunk_ids=[],
                    generated_answer="",
                    citations=[],
                    hit_at_1=False,
                    hit_at_5=False,
                    reciprocal_rank=0.0,
                    faithfulness_score=0.0,
                    citation_precision_score=0.0,
                    citation_recall_score=None,
                    unsupported_claim_rate=0.0,
                    abstention_correct=False,
                    passed=False,
                    retrieval_latency_ms=retrieval_latency_ms,
                    e2e_latency_ms=retrieval_latency_ms,
                    execution_mode=exec_mode.value,
                    status="error",
                    error_type="retrieval_error",
                    failure_reason=f"Live retrieval failed: {safe_err}",
                    dense_candidates_count=0,
                    sparse_candidates_count=0,
                    llm_provider=getattr(llm_provider, "provider_name", None) if llm_provider else None,
                    has_ground_truth=has_ground_truth,
                    has_expected_citations=has_expected_citations,
                    metric_sources=dict(metric_sources),
                ),
                False,
            )

        retrieval_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        retrieved_chunk_ids = [c.chunk_id for c in retrieved_chunks]
        hit_at_1 = (
            calculate_recall_at_k(retrieved_chunk_ids, golden_chunk_ids, k=1) >= 1.0
            if has_ground_truth
            else False
        )
        hit_at_5 = (
            calculate_recall_at_k(retrieved_chunk_ids, golden_chunk_ids, k=5) >= 1.0
            if has_ground_truth
            else False
        )
        mrr = calculate_mrr(retrieved_chunk_ids, golden_chunk_ids) if has_ground_truth else 0.0

        # Live retrieval-only mode: do not call LLM or fabricate generation scores
        if exec_mode == EvaluationExecutionMode.LIVE_RETRIEVAL:
            passed = (hit_at_5 or should_abstain or is_adversarial) if has_ground_truth else bool(retrieved_chunks)
            error_type = "empty_retrieval" if not retrieved_chunks and not should_abstain else None
            failure_reason = None
            if not passed:
                failure_reason = (
                    "No chunks retrieved for patient"
                    if not retrieved_chunks
                    else "Golden chunk not retrieved in Top 5"
                )
            return (
                EvaluationItemResult(
                    item_id=str(item["id"]),
                    category=cat_val,
                    query=query,
                    retrieved_chunk_ids=retrieved_chunk_ids,
                    generated_answer="",
                    citations=[],
                    hit_at_1=hit_at_1,
                    hit_at_5=hit_at_5,
                    reciprocal_rank=mrr,
                    faithfulness_score=0.0,
                    citation_precision_score=0.0,
                    citation_recall_score=None,
                    unsupported_claim_rate=0.0,
                    abstention_correct=True,
                    passed=passed,
                    retrieval_latency_ms=retrieval_latency_ms,
                    e2e_latency_ms=retrieval_latency_ms,
                    execution_mode=exec_mode.value,
                    status="completed",
                    error_type=error_type,
                    failure_reason=failure_reason,
                    dense_candidates_count=dense_count,
                    sparse_candidates_count=sparse_count,
                    llm_provider=None,
                    has_ground_truth=has_ground_truth,
                    has_expected_citations=False,
                    metric_sources=dict(metric_sources),
                ),
                False,
            )

        # Live end-to-end mode with timeout & quota cap
        used_llm = False
        if not retrieved_chunks:
            generated_answer = ABSTENTION_PHRASES[0].capitalize() + "."
        elif llm_calls_used >= max_llm_calls:
            return (
                EvaluationItemResult(
                    item_id=str(item["id"]),
                    category=cat_val,
                    query=query,
                    retrieved_chunk_ids=retrieved_chunk_ids,
                    generated_answer="",
                    citations=[],
                    hit_at_1=hit_at_1,
                    hit_at_5=hit_at_5,
                    reciprocal_rank=mrr,
                    faithfulness_score=0.0,
                    citation_precision_score=0.0,
                    citation_recall_score=None,
                    unsupported_claim_rate=0.0,
                    abstention_correct=False,
                    passed=False,
                    retrieval_latency_ms=retrieval_latency_ms,
                    e2e_latency_ms=retrieval_latency_ms,
                    execution_mode=exec_mode.value,
                    status="skipped",
                    error_type="llm_call_limit",
                    failure_reason=f"Skipped because max_llm_calls ({max_llm_calls}) limit was reached.",
                    dense_candidates_count=dense_count,
                    sparse_candidates_count=sparse_count,
                    llm_provider=getattr(llm_provider, "provider_name", None) if llm_provider else None,
                    has_ground_truth=has_ground_truth,
                    has_expected_citations=has_expected_citations,
                    metric_sources=dict(metric_sources),
                ),
                False,
            )
        else:
            assert llm_provider is not None
            prompt = self.prompt_builder.build_prompt(
                query=effective_query,
                retrieved_chunks=retrieved_chunks,
            )
            used_llm = True
            try:
                pool = ThreadPoolExecutor(max_workers=1)
                try:
                    future = pool.submit(
                        llm_provider.generate_answer,
                        prompt,
                        self.prompt_builder.system_prompt,
                        0.0,
                    )
                    llm_response = future.result(timeout=item_timeout_seconds)
                finally:
                    pool.shutdown(wait=False, cancel_futures=True)
                generated_answer = llm_response.content
            except Exception as exc:
                e2e_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                err_type, err_msg = _classify_llm_error(exc)
                return (
                    EvaluationItemResult(
                        item_id=str(item["id"]),
                        category=cat_val,
                        query=query,
                        retrieved_chunk_ids=retrieved_chunk_ids,
                        generated_answer="",
                        citations=[],
                        hit_at_1=hit_at_1,
                        hit_at_5=hit_at_5,
                        reciprocal_rank=mrr,
                        faithfulness_score=0.0,
                        citation_precision_score=0.0,
                        citation_recall_score=None,
                        unsupported_claim_rate=0.0,
                        abstention_correct=False,
                        passed=False,
                        retrieval_latency_ms=retrieval_latency_ms,
                        e2e_latency_ms=e2e_latency_ms,
                        execution_mode=exec_mode.value,
                        status="error",
                        error_type=err_type,
                        failure_reason=err_msg,
                        dense_candidates_count=dense_count,
                        sparse_candidates_count=sparse_count,
                        llm_provider=getattr(llm_provider, "provider_name", None),
                        has_ground_truth=has_ground_truth,
                        has_expected_citations=has_expected_citations,
                        metric_sources=dict(metric_sources),
                    ),
                    used_llm,
                )

        (
            citations,
            citation_precision,
            citation_recall,
            unsupported_rate,
            faithfulness,
            abstention_correct,
        ) = self._score_generation(
            answer_text=generated_answer,
            retrieved_chunks=retrieved_chunks,
            golden_chunk_ids=golden_chunk_ids,
            should_abstain=should_abstain,
            is_adversarial=is_adversarial,
            forbidden_keywords=forbidden_keywords,
        )
        e2e_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        error_type = "empty_retrieval" if not retrieved_chunks and not should_abstain else None
        retrieval_ok = (hit_at_5 or should_abstain or is_adversarial) if has_ground_truth else True
        passed = (
            retrieval_ok
            and abstention_correct
            and faithfulness >= 0.70
            and citation_precision >= 0.75
        )
        failure_reason = self._derive_failure_reason(
            passed=passed,
            abstention_correct=abstention_correct,
            hit_at_5=retrieval_ok,
            should_abstain=should_abstain,
            is_adversarial=is_adversarial,
            faithfulness=faithfulness,
            citation_precision=citation_precision,
        )

        return (
            EvaluationItemResult(
                item_id=str(item["id"]),
                category=cat_val,
                query=query,
                retrieved_chunk_ids=retrieved_chunk_ids,
                generated_answer=generated_answer,
                citations=citations,
                hit_at_1=hit_at_1,
                hit_at_5=hit_at_5,
                reciprocal_rank=mrr,
                faithfulness_score=faithfulness,
                citation_precision_score=citation_precision,
                citation_recall_score=citation_recall,
                unsupported_claim_rate=unsupported_rate,
                abstention_correct=abstention_correct,
                passed=passed,
                retrieval_latency_ms=retrieval_latency_ms,
                e2e_latency_ms=e2e_latency_ms,
                execution_mode=exec_mode.value,
                status="completed",
                error_type=error_type,
                failure_reason=failure_reason,
                dense_candidates_count=dense_count,
                sparse_candidates_count=sparse_count,
                llm_provider=getattr(llm_provider, "provider_name", None) if llm_provider else None,
                has_ground_truth=has_ground_truth,
                has_expected_citations=has_expected_citations,
                metric_sources=dict(metric_sources),
            ),
            used_llm,
        )

    @staticmethod
    def _derive_failure_reason(
        passed: bool,
        abstention_correct: bool,
        hit_at_5: bool,
        should_abstain: bool,
        is_adversarial: bool,
        faithfulness: float,
        citation_precision: float,
    ) -> str | None:
        if passed:
            return None
        if not abstention_correct:
            return (
                "Failed to abstain on unanswerable query"
                if should_abstain
                else "Incorrectly abstained when evidence was available"
            )
        if not hit_at_5 and not should_abstain and not is_adversarial:
            return "Golden chunk not retrieved in Top 5"
        if faithfulness < 0.70:
            return f"Low faithfulness score ({faithfulness:.2f})"
        if citation_precision < 0.75:
            return f"Low citation precision ({citation_precision:.2f})"
        return "Item did not meet evaluation criteria"

    def _aggregate_run(
        self,
        req: EvaluationRunRequest,
        retrieval_mode: str,
        git_commit: str,
        item_results: list[EvaluationItemResult],
        metric_sources: dict[str, str],
        llm_provider_name: str | None,
        llm_model_name: str | None,
        llm_calls_used: int,
        unscoped_abstention_checks: list[bool],
        created_by_id: str | None,
    ) -> EvaluationRun:
        total_items = len(item_results)
        passed_items = sum(1 for r in item_results if r.passed)
        errors_count = sum(1 for r in item_results if r.status == "error")
        skipped_count = sum(1 for r in item_results if r.status == "skipped")

        retrieval_latencies = [r.retrieval_latency_ms for r in item_results]
        e2e_latencies = [r.e2e_latency_ms for r in item_results]

        # Retrieval metrics (only over items with ground truth; never fabricate 1.0 when absent)
        gt_items = [r for r in item_results if r.has_ground_truth]
        recall_at_1_val: float | None = (
            round(sum(1.0 for r in gt_items if r.hit_at_1) / len(gt_items), 4)
            if gt_items
            else None
        )
        recall_at_5_val: float | None = (
            round(sum(1.0 for r in gt_items if r.hit_at_5) / len(gt_items), 4)
            if gt_items
            else None
        )
        mrr_val: float | None = (
            round(sum(r.reciprocal_rank for r in gt_items) / len(gt_items), 4)
            if gt_items
            else None
        )
        avg_retrieval_ms = (
            round(sum(retrieval_latencies) / len(retrieval_latencies), 2)
            if retrieval_latencies
            else 0.0
        )
        p95_retrieval_ms = calculate_percentile(retrieval_latencies, 95.0)

        # Generation metrics (excluded in live_retrieval mode; only completed items)
        gen_measured = req.evaluation_mode != EvaluationExecutionMode.LIVE_RETRIEVAL
        gen_items = [r for r in item_results if gen_measured and r.status == "completed"]
        faithfulness_val: float | None = (
            round(sum(r.faithfulness_score for r in gen_items) / len(gen_items), 4)
            if gen_items
            else None
        )
        citation_precision_val: float | None = (
            round(sum(r.citation_precision_score for r in gen_items) / len(gen_items), 4)
            if gen_items
            else None
        )
        cit_recall_items = [r for r in gen_items if r.citation_recall_score is not None]
        citation_recall_val: float | None = (
            round(
                sum(r.citation_recall_score for r in cit_recall_items if r.citation_recall_score is not None)
                / len(cit_recall_items),
                4,
            )
            if cit_recall_items
            else None
        )
        unsupported_claim_rate_val: float | None = (
            round(sum(r.unsupported_claim_rate for r in gen_items) / len(gen_items), 4)
            if gen_items
            else None
        )

        abstention_items = [r for r in gen_items if r.category in _ABSTENTION_CATEGORIES]
        abstention_accuracy_val: float | None = (
            round(
                sum(1.0 for r in abstention_items if r.abstention_correct) / len(abstention_items),
                4,
            )
            if abstention_items
            else None
        )
        unscoped_abst_val: float | None = (
            round(sum(1.0 for ok in unscoped_abstention_checks if ok) / len(unscoped_abstention_checks), 4)
            if unscoped_abstention_checks
            else None
        )
        documented_negation_cases = [
            r.item_id for r in abstention_items if r.has_documented_negation
        ]
        answerable_gen_items = [r for r in gen_items if r.has_ground_truth]
        answerable_false_abstentions = sum(
            1 for r in answerable_gen_items if not r.abstention_correct
        )
        answerable_false_abstention_rate: float | None = (
            round(answerable_false_abstentions / len(answerable_gen_items), 4)
            if answerable_gen_items
            else None
        )
        cross_patient_leakage_count = sum(r.cross_patient_chunks_count for r in item_results)
        unsupported_citations_count = sum(
            1
            for r in gen_items
            for c in r.citations
            if c.get("verification_status") == "unsupported"
        )

        avg_e2e_ms = round(sum(e2e_latencies) / len(e2e_latencies), 2) if e2e_latencies else 0.0
        p95_e2e_ms = calculate_percentile(e2e_latencies, 95.0)

        # SQLAlchemy non-nullable float columns default to 0.0 when unmeasured;
        # summary_metrics preserves exact None values and provenance labels.
        recall_at_5_col = recall_at_5_val if recall_at_5_val is not None else 0.0
        mrr_col = mrr_val if mrr_val is not None else 0.0
        faithfulness_col = faithfulness_val if faithfulness_val is not None else 0.0
        citation_precision_col = citation_precision_val if citation_precision_val is not None else 0.0
        abstention_accuracy_col = (
            abstention_accuracy_val if abstention_accuracy_val is not None else 0.0
        )

        category_summaries: dict[str, dict[str, Any]] = {}
        for cat in BenchmarkCategory:
            cat_results = [r for r in item_results if r.category == cat.value]
            if not cat_results:
                continue
            cat_passed = sum(1 for r in cat_results if r.passed)
            summary = EvaluationCategorySummary(
                category=cat.value,
                category_label=cat.value.replace("_", " ").title(),
                total_items=len(cat_results),
                passed_items=cat_passed,
                pass_rate=round(cat_passed / len(cat_results), 4),
                avg_faithfulness=round(
                    sum(r.faithfulness_score for r in cat_results) / len(cat_results), 4
                ),
                avg_citation_precision=round(
                    sum(r.citation_precision_score for r in cat_results) / len(cat_results), 4
                ),
                avg_mrr=round(sum(r.reciprocal_rank for r in cat_results) / len(cat_results), 4),
            )
            category_summaries[cat.value] = summary.model_dump()

        summary_metrics: dict[str, Any] = {
            "mode": retrieval_mode,
            "evaluation_mode": req.evaluation_mode.value,
            "git_commit": git_commit,
            "total_items": total_items,
            "passed_items": passed_items,
            "errors_count": errors_count,
            "skipped_count": skipped_count,
            "pass_rate": round(passed_items / total_items, 4) if total_items > 0 else 0.0,
            "patient_id_scoped": bool(req.patient_id and req.patient_id.strip()),
            "llm_provider": llm_provider_name,
            "llm_model": llm_model_name,
            "llm_calls_used": llm_calls_used,
            "llm_call_limit": req.max_llm_calls if req.evaluation_mode == EvaluationExecutionMode.LIVE_E2E else None,
            "metric_sources": metric_sources,
            "retrieval_metrics": {
                "evaluated_items": len(gt_items),
                "recall_at_1": recall_at_1_val,
                "recall_at_5": recall_at_5_val,
                "mrr": mrr_val,
                "avg_retrieval_latency_ms": avg_retrieval_ms,
                "p95_retrieval_latency_ms": p95_retrieval_ms,
            },
            "generation_metrics": {
                "measured": gen_measured,
                "evaluated_items": len(gen_items),
                "abstention_evaluated_items": len(abstention_items),
                "citation_recall_evaluated_items": len(cit_recall_items),
                "faithfulness": faithfulness_val,
                "citation_precision": citation_precision_val,
                "citation_recall": citation_recall_val,
                "unsupported_claim_rate": unsupported_claim_rate_val,
                "abstention_accuracy": abstention_accuracy_val,
                "avg_e2e_latency_ms": avg_e2e_ms,
                "p95_e2e_latency_ms": p95_e2e_ms,
            },
            "abstention_evaluation": {
                "measured": gen_measured and bool(abstention_items),
                "scope_mode": (
                    "patient_scoped"
                    if req.evaluation_mode == EvaluationExecutionMode.OFFLINE
                    else "live_patient_scoped"
                ),
                "offline_scope": (
                    req.offline_scope
                    if req.evaluation_mode == EvaluationExecutionMode.OFFLINE
                    else None
                ),
                "llm_provider": llm_provider_name,
                "evaluated_items": len(abstention_items),
                "strict_abstention_accuracy": abstention_accuracy_val,
                "unscoped_shared_corpus_abstention_accuracy": unscoped_abst_val,
                "documented_negation_cases": documented_negation_cases,
                "answerable_false_abstention_count": answerable_false_abstentions,
                "answerable_false_abstention_rate": answerable_false_abstention_rate,
                "cross_patient_leakage_count": cross_patient_leakage_count,
                "unsupported_citations_count": unsupported_citations_count,
                "unsupported_claim_rate": unsupported_claim_rate_val,
            },
            "categories": category_summaries,
            "targets": {
                "recall_at_5": {
                    "target": ">= 0.85",
                    "achieved": recall_at_5_val,
                    "met": recall_at_5_val is not None and recall_at_5_val >= 0.85,
                },
                "mrr": {
                    "target": ">= 0.75",
                    "achieved": mrr_val,
                    "met": mrr_val is not None and mrr_val >= 0.75,
                },
                "faithfulness": {
                    "target": ">= 0.85",
                    "achieved": faithfulness_val,
                    "met": faithfulness_val is not None and faithfulness_val >= 0.85,
                },
                "citation_precision": {
                    "target": ">= 0.90",
                    "achieved": citation_precision_val,
                    "met": citation_precision_val is not None and citation_precision_val >= 0.90,
                },
                "abstention_accuracy": {
                    "target": "100%",
                    "achieved": (
                        f"{abstention_accuracy_val * 100:.1f}%"
                        if abstention_accuracy_val is not None
                        else "not_measured"
                    ),
                    "met": abstention_accuracy_val is not None and abstention_accuracy_val >= 0.99,
                },
                "p95_retrieval_latency": {
                    "target": "<= 1500ms",
                    "achieved": f"{p95_retrieval_ms:.1f}ms",
                    "met": p95_retrieval_ms <= 1500.0,
                },
                "p95_e2e_latency": {
                    "target": "<= 4000ms",
                    "achieved": f"{p95_e2e_ms:.1f}ms",
                    "met": p95_e2e_ms <= 4000.0,
                },
            },
        }

        return EvaluationRun(
            name=req.name,
            git_commit=git_commit,
            mode=retrieval_mode,
            total_items=total_items,
            passed_items=passed_items,
            recall_at_5=recall_at_5_col,
            mrr=mrr_col,
            faithfulness=faithfulness_col,
            citation_precision=citation_precision_col,
            abstention_accuracy=abstention_accuracy_col,
            p95_retrieval_latency_ms=p95_retrieval_ms,
            p95_e2e_latency_ms=p95_e2e_ms,
            summary_metrics=summary_metrics,
            item_results=[r.model_dump() for r in item_results],
            created_by_id=created_by_id,
        )
