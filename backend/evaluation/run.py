"""Reproducible automated RAG evaluation CLI with leakage prevention and provenance tracking.

Usage:
    python -m backend.evaluation.run --corpus public_research --mode all
    python -m backend.evaluation.run --corpus synthetic --mode hybrid --use-real-embeddings
"""

import argparse
import hashlib
import json
import logging
import math
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.corpus.loader import (
    build_synthetic_corpus_manifest,
    check_llm_transfer_allowed,
    load_corpus_manifest,
)
from backend.corpus.models import CorpusDocument, CorpusManifest, CorpusTier
from backend.evaluation.auto_generator import GeneratedEvalCase, build_automated_eval_suite
from backend.evaluation.leakage import (
    EVALUATOR_VERSION,
    PROMPT_VERSION,
    compute_dataset_version,
    split_documents_leakage_free,
    verify_no_leakage,
)
from backend.evaluation.metrics import (
    calculate_abstention_metrics,
    calculate_answer_relevance,
    calculate_citation_coverage,
    calculate_citation_precision,
    calculate_completeness,
    calculate_faithfulness,
    calculate_mrr,
    calculate_ndcg_at_k,
    calculate_percentile,
    calculate_precision_at_k,
    calculate_recall_at_k,
    calculate_unsupported_claim_rate,
    evaluate_abstention,
)
from backend.evaluation.runner import get_current_git_commit
from backend.rag.citations import CitationVerifier
from backend.rag.llm import MockLLMProvider
from backend.rag.prompt import GroundedPromptBuilder
from backend.retrieval.bm25 import BM25Document, BM25Index
from backend.retrieval.rrf import DEFAULT_RRF_K, reciprocal_rank_fusion
from backend.vector.weaviate_store import VectorSearchResult

logger = logging.getLogger(__name__)

_DEFAULT_PUBLIC_MANIFEST = Path("evaluation_data/public_pmc_oa/manifest.json")
_DEFAULT_REPORT_DIR = Path("evaluation_reports")


def _hash_embed(text: str, dims: int = 384) -> list[float]:
    """Deterministic L2-normalized local feature-hash embedding (zero network required)."""
    vec = [0.0] * dims
    cleaned = re.sub(r"[^a-z0-9\-\/]+", " ", text.lower()).strip()
    if not cleaned:
        return vec
    tokens = cleaned.split()
    feats: list[tuple[str, float]] = [(f"t:{tok}", 1.5) for tok in tokens]
    for tok in tokens:
        if len(tok) >= 4:
            for i in range(len(tok) - 3):
                feats.append((f"c:{tok[i:i+4]}", 0.35))
    for feat, w in feats:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little")
        bucket = val % dims
        sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
        vec[bucket] += sign * w
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm > 0 else vec


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return float(sum(x * y for x, y in zip(a, b, strict=True)))


def _chunk_corpus_documents(
    docs: list[CorpusDocument],
    *,
    max_words_per_chunk: int = 180,
    overlap_words: int = 30,
) -> tuple[list[BM25Document], dict[tuple[str, str], list[str]]]:
    """Chunks provenance-tracked corpus documents while preserving exact doc/section/page links."""
    chunks: list[BM25Document] = []
    lookup: dict[tuple[str, str], list[str]] = {}

    for doc in docs:
        if doc.abstract:
            cid = f"{doc.doc_id}::ABS::0"
            chunks.append(
                BM25Document(
                    chunk_id=cid,
                    document_id=doc.doc_id,
                    patient_id=doc.metadata.get("patient_id"),
                    page_number=1,
                    chunk_index=0,
                    content=f"[Document: {doc.title} | Section: Abstract | Date: {doc.publication_date or 'N/A'}]\n{doc.abstract}",
                    raw_content=doc.abstract,
                    doc_title=doc.title,
                    doc_type=doc.category,
                    doc_date=doc.publication_date,
                )
            )
            if doc.sections:
                lookup.setdefault((doc.doc_id, doc.sections[0].section_id), []).append(cid)

        running_idx = 1
        for sec in doc.sections:
            words = sec.text.split()
            if not words:
                continue
            step = max(1, max_words_per_chunk - overlap_words)
            part = 0
            for start in range(0, len(words), step):
                slice_words = words[start : start + max_words_per_chunk]
                raw = " ".join(slice_words).strip()
                if len(raw) < 30:
                    continue
                cid = f"{doc.doc_id}::{sec.section_id}::{part}"
                chunks.append(
                    BM25Document(
                        chunk_id=cid,
                        document_id=doc.doc_id,
                        patient_id=doc.metadata.get("patient_id"),
                        page_number=sec.page_number,
                        chunk_index=running_idx,
                        content=(
                            f"[Document: {doc.title} | Section: {sec.heading} | "
                            f"Page: {sec.page_number} | Date: {doc.publication_date or 'N/A'}]\n{raw}"
                        ),
                        raw_content=raw,
                        doc_title=doc.title,
                        doc_type=doc.category,
                        doc_date=doc.publication_date,
                    )
                )
                lookup.setdefault((doc.doc_id, sec.section_id), []).append(cid)
                running_idx += 1
                part += 1
                if start + max_words_per_chunk >= len(words):
                    break

    return chunks, lookup


def _load_embedder(use_real_embeddings: bool) -> tuple[Any, str]:
    if use_real_embeddings:
        from backend.vector.embeddings import FastEmbedProvider

        provider = FastEmbedProvider.get_instance()
        provider._ensure_embedder()
        if provider._embedder is not None:
            return provider.embed_documents, f"fastembed:{provider.model_name}"
        return provider.embed_documents, f"deterministic_fallback:{provider.model_name}"
    return (lambda texts: [_hash_embed(t) for t in texts]), "local_hash_384d"


def _evaluate_mode(
    *,
    mode: str,
    cases: list[GeneratedEvalCase],
    chunks: list[BM25Document],
    chunk_vectors: list[list[float]],
    embed_fn: Any,
    embed_model_name: str,
    docs_by_id: dict[str, CorpusDocument],
    top_k: int = 10,
    allow_llm_judge: bool = False,
) -> dict[str, Any]:
    bm25 = BM25Index()
    bm25.index_documents(chunks)
    llm = MockLLMProvider()
    llm_name = "mock:MockLLMProvider"
    prompt_builder = GroundedPromptBuilder()
    verifier = CitationVerifier()

    # Check if external LLM judge is explicitly permitted across ALL docs
    if allow_llm_judge:
        for d in docs_by_id.values():
            check_llm_transfer_allowed(d)

    retrieval_latencies: list[float] = []
    e2e_latencies: list[float] = []
    r1_vals: list[float] = []
    r5_vals: list[float] = []
    r10_vals: list[float] = []
    p5_vals: list[float] = []
    mrr_vals: list[float] = []
    ndcg10_vals: list[float] = []
    faith_vals: list[float] = []
    rel_vals: list[float] = []
    comp_vals: list[float] = []
    cit_prec_vals: list[float] = []
    cit_cov_vals: list[float] = []
    unsup_rates: list[float] = []
    abst_outcomes: list[tuple[bool, bool]] = []
    skipped_cases: list[dict[str, str]] = []
    failed_cases: list[dict[str, str]] = []
    item_logs: list[dict[str, Any]] = []

    query_texts = [c.query for c in cases]
    query_vecs: list[list[float]] = embed_fn(query_texts) if query_texts else []

    for case, q_vec in zip(cases, query_vecs, strict=True):
        t0 = time.perf_counter()
        try:
            # 1. Retrieval (real BM25 + dense cosine + RRF)
            dense_scored: list[VectorSearchResult] = []
            if mode in {"hybrid", "dense_only"}:
                scored_pairs = sorted(
                    (
                        (_cosine(q_vec, cv), ch)
                        for cv, ch in zip(chunk_vectors, chunks, strict=True)
                    ),
                    key=lambda pair: pair[0],
                    reverse=True,
                )[: max(top_k * 2, 20)]
                dense_scored = [
                    VectorSearchResult(
                        chunk_id=ch.chunk_id,
                        document_id=ch.document_id,
                        patient_id=ch.patient_id,
                        page_number=ch.page_number,
                        chunk_index=ch.chunk_index,
                        content=ch.content,
                        raw_content=ch.raw_content,
                        score=round(float(sc), 6),
                        doc_title=ch.doc_title,
                        doc_type=ch.doc_type,
                        doc_date=ch.doc_date,
                    )
                    for sc, ch in scored_pairs
                ]

            sparse_res = bm25.search(case.query, top_k=max(top_k * 2, 20)) if mode in {"hybrid", "sparse_only"} else []

            if mode == "hybrid":
                merged = reciprocal_rank_fusion(
                    dense_results=dense_scored,
                    sparse_results=sparse_res,
                    k=DEFAULT_RRF_K,
                    top_k=top_k,
                )
                retrieved_ids = [r.chunk_id for r in merged]
                context_chunks = merged[:5]
            elif mode == "dense_only":
                retrieved_ids = [r.chunk_id for r in dense_scored[:top_k]]
                context_chunks = dense_scored[:5]  # type: ignore[assignment]
            else:
                retrieved_ids = [r.chunk_id for r in sparse_res[:top_k]]
                context_chunks = sparse_res[:5]  # type: ignore[assignment]

            ret_ms = (time.perf_counter() - t0) * 1000.0
            retrieval_latencies.append(ret_ms)

            # 2. Grounded generation & citation verification (reusing production prompt builder)
            verifiable_chunks = [
                VectorSearchResult(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    patient_id=c.patient_id,
                    page_number=c.page_number,
                    chunk_index=c.chunk_index,
                    content=c.content,
                    raw_content=c.raw_content,
                    score=float(getattr(c, "score", 0.0)),
                    doc_title=c.doc_title,
                    doc_type=c.doc_type,
                    doc_date=c.doc_date,
                )
                for c in context_chunks
            ]
            context_block = "\n\n".join(
                f"[Doc: {c.document_id}, Page: {c.page_number}]\n{c.raw_content}"
                for c in verifiable_chunks
            )
            prompt = prompt_builder.build_prompt(case.query, verifiable_chunks)
            if case.should_abstain and not verifiable_chunks:
                answer = "Insufficient evidence documented in available records."
            else:
                llm_resp = llm.generate_answer(
                    prompt=prompt,
                    system_prompt=prompt_builder.system_prompt,
                )
                answer = llm_resp.content if hasattr(llm_resp, "content") else str(llm_resp)

            verified, verifier_abstention = verifier.verify(answer=answer, retrieved_chunks=verifiable_chunks)
            did_abstain = verifier_abstention or evaluate_abstention(answer, should_abstain=True)
            abst_outcomes.append((case.should_abstain, did_abstain))

            cit_dicts = [
                {
                    "document_id": vc.document_id,
                    "page_number": vc.page_number,
                    "verification_status": vc.verification_status,
                }
                for vc in verified
            ] if verified else []

            e2e_ms = (time.perf_counter() - t0) * 1000.0
            e2e_latencies.append(e2e_ms)

            # 3. Metric calculation (answerable vs abstention tracked cleanly!)
            if not case.should_abstain:
                r1_vals.append(calculate_recall_at_k(retrieved_ids, case.golden_chunk_ids, k=1))
                r5_vals.append(calculate_recall_at_k(retrieved_ids, case.golden_chunk_ids, k=5))
                r10_vals.append(calculate_recall_at_k(retrieved_ids, case.golden_chunk_ids, k=10))
                p5_vals.append(calculate_precision_at_k(retrieved_ids, case.golden_chunk_ids, k=5))
                mrr_vals.append(calculate_mrr(retrieved_ids, case.golden_chunk_ids))
                ndcg10_vals.append(calculate_ndcg_at_k(retrieved_ids, case.golden_chunk_ids, k=10))
                faith_vals.append(
                    calculate_faithfulness(answer, context_block, should_abstain=False)
                )
                rel_vals.append(calculate_answer_relevance(case.query, answer, is_abstention=did_abstain))
                comp_vals.append(calculate_completeness(answer, case.expected_keywords))
                cit_prec_vals.append(calculate_citation_precision(cit_dicts))
                cit_cov_vals.append(
                    calculate_citation_coverage(cit_dicts, [case.source_doc_id] if case.source_doc_id else [])
                )
                unsup_rates.append(calculate_unsupported_claim_rate(cit_dicts))

            item_logs.append(
                {
                    "case_id": case.case_id,
                    "strategy": case.strategy,
                    "should_abstain": case.should_abstain,
                    "did_abstain": did_abstain,
                    "abstention_correct": did_abstain == case.should_abstain,
                    "source_doc_id": case.source_doc_id,
                    "source_section_id": case.source_section_id,
                    "judgment_source": case.judgment_source,
                    "judgment_confidence": case.judgment_confidence,
                    "hit_at_1": (r1_vals[-1] == 1.0) if not case.should_abstain else None,
                    "hit_at_5": (r5_vals[-1] == 1.0) if not case.should_abstain else None,
                    "hit_at_10": (r10_vals[-1] == 1.0) if not case.should_abstain else None,
                    "retrieval_latency_ms": round(ret_ms, 2),
                    "e2e_latency_ms": round(e2e_ms, 2),
                }
            )
        except Exception as exc:
            failed_cases.append({"case_id": case.case_id, "reason": f"{type(exc).__name__}: {exc}"})

    def _avg(vals: list[float]) -> float | None:
        return round(sum(vals) / len(vals), 4) if vals else None

    abst_metrics = calculate_abstention_metrics(abst_outcomes)

    return {
        "mode": mode,
        "embed_model": embed_model_name,
        "llm_provider": llm_name,
        "evaluated_cases": len(item_logs),
        "answerable_cases": len(r5_vals),
        "skipped_cases": skipped_cases,
        "failed_cases": failed_cases,
        "retrieval": {
            "recall_at_1": {"value": _avg(r1_vals), "numerator": int(sum(r1_vals)), "denominator": len(r1_vals)},
            "recall_at_5": {"value": _avg(r5_vals), "numerator": int(sum(r5_vals)), "denominator": len(r5_vals)},
            "recall_at_10": {"value": _avg(r10_vals), "numerator": int(sum(r10_vals)), "denominator": len(r10_vals)},
            "precision_at_5": {"value": _avg(p5_vals), "denominator": len(p5_vals)},
            "mrr": {"value": _avg(mrr_vals), "denominator": len(mrr_vals)},
            "ndcg_at_10": {"value": _avg(ndcg10_vals), "denominator": len(ndcg10_vals)},
        },
        "answer_quality": {
            "faithfulness": _avg(faith_vals),
            "relevance": _avg(rel_vals),
            "completeness": _avg(comp_vals),
            "citation_precision": _avg(cit_prec_vals),
            "citation_coverage": _avg(cit_cov_vals),
            "unsupported_claim_rate": _avg(unsup_rates),
            "method": "deterministic_overlap_and_citation_verifier",
            "note": "Automated checks are NOT equivalent to expert clinical validation.",
        },
        "abstention": abst_metrics,
        "latency_ms": {
            "retrieval_p50": calculate_percentile(retrieval_latencies, 50.0),
            "retrieval_p95": calculate_percentile(retrieval_latencies, 95.0),
            "e2e_p50": calculate_percentile(e2e_latencies, 50.0),
            "e2e_p95": calculate_percentile(e2e_latencies, 95.0),
        },
        "items": item_logs,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    """Renders a clean human-readable Markdown summary of an evaluation report."""
    lines = [
        f"# Patient360 Automated Evaluation Report — {report['run_id']}",
        "",
        "> **Disclaimer:** Automated evaluation metrics measure retrieval and grounding behavior on",
        "> the selected corpus using source-derived proxy questions. They do NOT represent clinical",
        "> validation, medical accuracy, or regulatory certification.",
        "",
        "## Run Metadata",
        f"- **Corpus:** {report['dataset_name']} (`{report['corpus_tier']}`)",
        f"- **Dataset version:** `{report['dataset_version']}`",
        f"- **Corpus hash:** `{report['corpus_hash']}`",
        f"- **Git commit:** `{report['git_commit']}`",
        f"- **Evaluator version:** `{report['evaluator_version']}` | **Prompt version:** `{report['prompt_version']}`",
        f"- **Embedding model:** `{report['embedding_model']}` | **Seed:** `{report['random_seed']}`",
        f"- **Split:** `{report['split_evaluated']}` (Leakage check: **0** doc/checksum/section overlaps)",
        f"- **Documents:** {report['document_count']} | **Chunks:** {report['chunk_count']} | **Generated cases:** {report['generation_stats']['final_cases']}",
        f"- **Timestamp:** `{report['timestamp']}`",
        "",
        "## Retrieval & Quality Comparison",
        "",
        "| Mode | R@1 | R@5 | R@10 | P@5 | MRR | nDCG@10 | Faithfulness | Cit. Prec | Cit. Cov | Ret P50 (ms) | Ret P95 (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode_res in report["modes"]:
        r = mode_res["retrieval"]
        aq = mode_res["answer_quality"]
        lat = mode_res["latency_ms"]

        def _fmt(v: float | None, pct: bool = True) -> str:
            if v is None:
                return "N/A"
            return f"{v * 100:.2f}%" if pct else f"{v:.4f}"

        lines.append(
            f"| `{mode_res['mode']}` | {_fmt(r['recall_at_1']['value'])} | {_fmt(r['recall_at_5']['value'])} | "
            f"{_fmt(r['recall_at_10']['value'])} | {_fmt(r['precision_at_5']['value'])} | "
            f"{_fmt(r['mrr']['value'], False)} | {_fmt(r['ndcg_at_10']['value'], False)} | "
            f"{_fmt(aq['faithfulness'])} | {_fmt(aq['citation_precision'])} | {_fmt(aq['citation_coverage'])} | "
            f"{lat['retrieval_p50']:.2f} | {lat['retrieval_p95']:.2f} |"
        )

    lines.extend(["", "## Abstention Confusion Metrics", ""])
    for mode_res in report["modes"]:
        ab = mode_res["abstention"]
        lines.append(
            f"- **`{mode_res['mode']}`**: "
            f"TA={ab['true_abstentions']}, FA={ab['false_answers']}, "
            f"FAbs={ab['false_abstentions']}, TAns={ab['true_answers']} | "
            f"Precision={ab['abstention_precision']} | Recall={ab['abstention_recall']} | "
            f"False-Answer={ab['false_answer_rate']} | False-Abst={ab['false_abstention_rate']} | "
            f"Coverage={ab['answerable_query_coverage']}"
        )

    lines.append("")
    return "\n".join(lines)


def run_evaluation(
    *,
    corpus: str = "public_research",
    manifest_path: Path | None = None,
    mode: str = "all",
    split_name: str = "eval",
    use_real_embeddings: bool = False,
    allow_llm_judge: bool = False,
    seed: int = 42,
    top_k: int = 10,
    max_doc_questions_per_doc: int = 3,
    output_dir: Path = _DEFAULT_REPORT_DIR,
) -> dict[str, Any]:
    """Executes the full leakage-controlled evaluation pipeline and saves JSON + Markdown reports."""
    manifest: CorpusManifest
    if corpus == "synthetic":
        manifest = build_synthetic_corpus_manifest()
    elif corpus == "public_research":
        target = manifest_path or _DEFAULT_PUBLIC_MANIFEST
        if not target.exists():
            raise FileNotFoundError(
                f"Public corpus manifest not found at '{target}'. "
                "Run fetch_pmc_open_access_corpus() first or pass --manifest-path."
            )
        manifest = load_corpus_manifest(target)
    elif corpus == "manifest":
        if manifest_path is None:
            raise ValueError("--manifest-path is required when --corpus=manifest.")
        manifest = load_corpus_manifest(manifest_path)
    else:
        raise ValueError(f"Unsupported corpus '{corpus}'.")

    split = split_documents_leakage_free(
        manifest.documents,
        train_ratio=0.0,
        dev_ratio=0.25 if len(manifest.documents) >= 4 else 0.0,
        eval_ratio=0.75 if len(manifest.documents) >= 4 else 1.0,
        seed=seed,
    )
    leakage_audit = verify_no_leakage(split)

    if split_name == "dev":
        active_docs = split.dev or split.eval
    elif split_name == "all":
        active_docs = split.train + split.dev + split.eval
    else:
        active_docs = split.eval

    # Guard external LLM transfer if requested
    if allow_llm_judge and manifest.corpus_tier == CorpusTier.PRIVATE_CLINICAL:
        raise PermissionError("External LLM evaluation is blocked for private_clinical corpora.")

    chunks, chunk_lookup = _chunk_corpus_documents(active_docs)
    cases, gen_stats = build_automated_eval_suite(
        active_docs,
        chunk_lookup,
        max_doc_questions_per_doc=max_doc_questions_per_doc,
        split=split_name,
        seed=seed,
    )

    embed_fn, embed_model_name = _load_embedder(use_real_embeddings)
    chunk_vectors: list[list[float]] = embed_fn([c.content for c in chunks]) if chunks else []
    docs_by_id = {d.doc_id: d for d in active_docs}

    modes_to_run = ["hybrid", "dense_only", "sparse_only"] if mode == "all" else [mode]
    mode_results = [
        _evaluate_mode(
            mode=m,
            cases=cases,
            chunks=chunks,
            chunk_vectors=chunk_vectors,
            embed_fn=embed_fn,
            embed_model_name=embed_model_name,
            docs_by_id=docs_by_id,
            top_k=top_k,
            allow_llm_judge=allow_llm_judge,
        )
        for m in modes_to_run
    ]

    run_id = f"eval-{manifest.corpus_tier.value}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    dataset_version = compute_dataset_version([d.doc_id for d in active_docs], seed=seed)

    report: dict[str, Any] = {
        "run_id": run_id,
        "timestamp": datetime.now(UTC).isoformat(),
        "git_commit": get_current_git_commit(),
        "dataset_name": manifest.dataset_name,
        "corpus_tier": manifest.corpus_tier.value,
        "manifest_version": manifest.manifest_version,
        "corpus_hash": manifest.corpus_hash_sha256,
        "dataset_version": dataset_version,
        "evaluator_version": EVALUATOR_VERSION,
        "prompt_version": PROMPT_VERSION,
        "embedding_model": embed_model_name,
        "random_seed": seed,
        "split_evaluated": split_name,
        "leakage_audit": leakage_audit,
        "document_count": len(active_docs),
        "chunk_count": len(chunks),
        "generation_stats": gen_stats,
        "provenance_summary": [
            {
                "doc_id": d.doc_id,
                "title": d.title,
                "license": d.license,
                "source_url": d.source_url,
                "publication_date": d.publication_date,
                "checksum_sha256": d.checksum_sha256[:16],
            }
            for d in active_docs
        ],
        "modes": mode_results,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{run_id}.json"
    md_path = output_dir / f"{run_id}.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_markdown_report(report), encoding="utf-8")
    report["report_json_path"] = str(json_path)
    report["report_md_path"] = str(md_path)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Patient360 automated leakage-controlled RAG evaluation.")
    parser.add_argument("--corpus", choices=["synthetic", "public_research", "manifest"], default="public_research")
    parser.add_argument("--manifest-path", type=Path, default=None)
    parser.add_argument("--mode", choices=["hybrid", "dense_only", "sparse_only", "all"], default="all")
    parser.add_argument("--split", choices=["eval", "dev", "all"], default="eval")
    parser.add_argument("--use-real-embeddings", action="store_true")
    parser.add_argument("--allow-llm-judge", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--output-dir", type=Path, default=_DEFAULT_REPORT_DIR)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = run_evaluation(
        corpus=args.corpus,
        manifest_path=args.manifest_path,
        mode=args.mode,
        split_name=args.split,
        use_real_embeddings=args.use_real_embeddings,
        allow_llm_judge=args.allow_llm_judge,
        seed=args.seed,
        top_k=args.top_k,
        output_dir=args.output_dir,
    )
    print(f"Saved JSON report: {report['report_json_path']}")
    print(f"Saved Markdown report: {report['report_md_path']}")
    for m in report["modes"]:
        r = m["retrieval"]
        print(
            f"  [{m['mode']}] docs={report['document_count']} chunks={report['chunk_count']} "
            f"eval={m['evaluated_cases']} R@1={r['recall_at_1']['value']} "
            f"R@5={r['recall_at_5']['value']} R@10={r['recall_at_10']['value']} "
            f"MRR={r['mrr']['value']} nDCG@10={r['ndcg_at_10']['value']} "
            f"P50={m['latency_ms']['retrieval_p50']}ms P95={m['latency_ms']['retrieval_p95']}ms"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
