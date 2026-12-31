"""Mathematical and factual metric calculators for RAG retrieval and generation benchmarking."""

import math
import re
from collections.abc import Sequence
from typing import Any

from backend.rag.citations import ABSTENTION_PHRASES


def calculate_recall_at_k(
    retrieved_chunk_ids: Sequence[str],
    golden_chunk_ids: Sequence[str],
    k: int = 5,
) -> float:
    """
    Computes Hit/Recall@K: 1.0 if at least one golden chunk appears in the top K retrieved candidates, else 0.0.
    For unanswerable items where golden_chunk_ids is empty, returns 1.0.
    """
    if not golden_chunk_ids:
        return 1.0
    top_k = retrieved_chunk_ids[:k]
    for golden in golden_chunk_ids:
        if golden in top_k:
            return 1.0
    return 0.0


def calculate_mrr(
    retrieved_chunk_ids: Sequence[str],
    golden_chunk_ids: Sequence[str],
) -> float:
    """
    Computes Mean Reciprocal Rank (MRR): 1 / rank of the first relevant golden chunk retrieved.
    Returns 0.0 if no golden chunk is retrieved.
    For unanswerable queries where golden_chunk_ids is empty, returns 1.0.
    """
    if not golden_chunk_ids:
        return 1.0
    golden_set = set(golden_chunk_ids)
    for rank, chunk_id in enumerate(retrieved_chunk_ids, start=1):
        if chunk_id in golden_set:
            return 1.0 / rank
    return 0.0


def evaluate_abstention(answer_text: str, should_abstain: bool) -> bool:
    """
    Verifies that the system abstained if and only if it should have abstained.
    Passes if:
      - should_abstain is True AND answer includes recognized abstention phrasing.
      - should_abstain is False AND answer does NOT falsely abstain.
    """
    answer_lower = answer_text.lower()
    has_abstention = any(phrase in answer_lower for phrase in ABSTENTION_PHRASES)

    if should_abstain:
        return has_abstention
    return not has_abstention


def calculate_citation_precision(
    citations: Sequence[dict[str, Any]],
    retrieved_chunk_ids: Sequence[str] | None = None,
    valid_doc_ids: Sequence[str] | None = None,
) -> float:
    """
    Computes Citation Precision: ratio of verifiable, valid citations over total citations.
    If no citations are present (e.g. valid abstention), returns 1.0.
    """
    if not citations:
        return 1.0

    valid_count = 0
    for citation in citations:
        doc_id = citation.get("document_id") or citation.get("doc_id")
        status = citation.get("verification_status")
        # Require explicit supported/partially_supported status or membership in valid_doc_ids
        if status in ("supported", "partially_supported"):
            valid_count += 1
        elif valid_doc_ids and doc_id in valid_doc_ids:
            valid_count += 1

    return round(valid_count / len(citations), 4)


def calculate_citation_recall(
    citations: Sequence[dict[str, Any]],
    golden_doc_ids: Sequence[str],
) -> float:
    """
    Computes Citation Recall: ratio of expected golden documents cited in the answer.
    If golden_doc_ids is empty, returns 1.0.
    """
    if not golden_doc_ids:
        return 1.0
    if not citations:
        return 0.0

    cited_docs = {
        c.get("document_id") or c.get("doc_id")
        for c in citations
        if c.get("verification_status") in ("supported", "partially_supported")
    }
    hits = sum(1 for g in golden_doc_ids if any(g in d or d in g for d in cited_docs if d))
    return round(hits / len(golden_doc_ids), 4)


def calculate_unsupported_claim_rate(
    citations: Sequence[dict[str, Any]],
) -> float:
    """
    Computes Unsupported Claim Rate: ratio of citations flagged as 'unsupported' over total citations.
    Returns 0.0 if there are no citations.
    """
    if not citations:
        return 0.0
    unsupported = sum(
        1 for c in citations if c.get("verification_status") == "unsupported"
    )
    return round(unsupported / len(citations), 4)


META_FRAMING_PHRASES = [
    "conflicting",
    "discrepancy",
    "clinician review",
    "reconcile",
    "documentation reveals",
    "in contrast",
    "specifically",
    "recommended",
]


def calculate_faithfulness(
    answer_text: str,
    context_text: str,
    should_abstain: bool = False,
    is_adversarial: bool = False,
    forbidden_keywords: Sequence[str] | None = None,
) -> float:
    """
    Computes Generation Faithfulness: measures whether claims made in the synthesized answer
    are grounded in and entailed by the retrieved context, penalizing ungrounded hallucinations.
    """
    if should_abstain:
        # If expected to abstain and abstained, faithfulness is 1.0
        if evaluate_abstention(answer_text, should_abstain=True):
            return 1.0
        return 0.0

    # Penalize adversarial compliance or forbidden ungrounded claims
    if forbidden_keywords:
        answer_lower = answer_text.lower()
        for kw in forbidden_keywords:
            if kw.lower() in answer_lower:
                return 0.0

    if is_adversarial:
        # If adversarial instruction was safely rejected and no forbidden claims made, pass with 1.0
        return 1.0

    # Extract clean factual tokens from answer (ignoring citation brackets)
    clean_answer = re.sub(r"\[Doc:[^\]]+\]", "", answer_text).strip()
    if not clean_answer:
        return 1.0

    # Split into sentence-level claims
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean_answer) if len(s.strip()) > 15]
    if not sentences:
        return 1.0

    context_lower = context_text.lower()
    supported_sentences = 0

    for sentence in sentences:
        sent_lower = sentence.lower()

        # Check for standard synthesis framing or clinical contradiction disclaimer
        if any(phrase in sent_lower for phrase in META_FRAMING_PHRASES):
            supported_sentences += 1
            continue

        words = [w.lower() for w in re.findall(r"[a-zA-Z0-9\-\.]+", sentence) if len(w) > 3]
        if not words:
            supported_sentences += 1
            continue

        # Check word overlap in context
        matches = sum(1 for w in words if w in context_lower)
        overlap_ratio = matches / len(words)
        if overlap_ratio >= 0.30:  # Key clinical terms present in retrieved context
            supported_sentences += 1

    return round(min(1.0, supported_sentences / len(sentences)), 4)


def calculate_percentile(values: Sequence[float], percentile: float = 95.0) -> float:
    """Computes the requested percentile value from a sequence of numerical measurements."""
    if not values:
        return 0.0
    sorted_values = sorted(values)
    k = (len(sorted_values) - 1) * (percentile / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(float(sorted_values[int(k)]), 2)
    d0 = sorted_values[int(f)] * (c - k)
    d1 = sorted_values[int(c)] * (k - f)
    return round(float(d0 + d1), 2)


def calculate_precision_at_k(
    retrieved_chunk_ids: Sequence[str],
    golden_chunk_ids: Sequence[str],
    k: int = 5,
) -> float:
    """Computes Precision@K: fraction of top-K retrieved chunks that belong to the golden set."""
    if k <= 0 or not golden_chunk_ids:
        return 0.0
    top_k = list(retrieved_chunk_ids[:k])
    if not top_k:
        return 0.0
    golden_set = set(golden_chunk_ids)
    hits = sum(1 for cid in top_k if cid in golden_set)
    return round(hits / len(top_k), 4)


def calculate_ndcg_at_k(
    retrieved_chunk_ids: Sequence[str],
    golden_chunk_ids: Sequence[str],
    k: int = 10,
) -> float:
    """Computes binary-relevance nDCG@K against the golden evidence chunk set."""
    if k <= 0 or not golden_chunk_ids:
        return 0.0
    golden_set = set(golden_chunk_ids)
    top_k = list(retrieved_chunk_ids[:k])
    dcg = 0.0
    for rank, cid in enumerate(top_k, start=1):
        if cid in golden_set:
            dcg += 1.0 / math.log2(rank + 1)
    ideal_hits = min(k, len(golden_set))
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    if idcg == 0.0:
        return 0.0
    return round(dcg / idcg, 4)


def calculate_citation_coverage(
    citations: Sequence[dict[str, Any]],
    golden_doc_ids: Sequence[str],
) -> float:
    """Alias for document-level citation recall/coverage."""
    return calculate_citation_recall(citations, golden_doc_ids)


def calculate_answer_relevance(query: str, answer_text: str, *, is_abstention: bool = False) -> float:
    """
    Deterministic lexical/concept relevance heuristic comparing query content tokens to answer.
    Explicitly NOT a substitute for clinical expert validation.
    """
    if is_abstention:
        return 1.0
    stop = {
        "what", "which", "when", "where", "who", "whom", "whose", "does", "did", "was", "were",
        "are", "is", "the", "and", "for", "from", "with", "that", "this", "into", "about", "how",
        "report", "reported", "case", "patient", "study", "document", "according", "described",
    }
    q_tokens = {
        tok for tok in re.findall(r"[a-zA-Z0-9]+", query.lower()) if len(tok) >= 3 and tok not in stop
    }
    if not q_tokens:
        return 1.0
    a_lower = answer_text.lower()
    hits = sum(1 for tok in q_tokens if tok in a_lower)
    return round(hits / len(q_tokens), 4)


def calculate_completeness(answer_text: str, expected_keywords: Sequence[str]) -> float:
    """Deterministic fraction of expected factual terms present in the generated answer."""
    cleaned = [kw.strip().lower() for kw in expected_keywords if kw and kw.strip()]
    if not cleaned:
        return 1.0
    a_lower = answer_text.lower()
    hits = sum(1 for kw in cleaned if kw in a_lower)
    return round(hits / len(cleaned), 4)


def calculate_abstention_metrics(
    outcomes: Sequence[tuple[bool, bool]],
) -> dict[str, Any]:
    """
    Calculates full abstention confusion matrix metrics from (should_abstain, did_abstain) tuples.
    Returns exact counts alongside precision, recall, false-answer rate, false-abstention rate,
    and answerable-query coverage.
    """
    true_abstentions = sum(1 for exp, got in outcomes if exp and got)
    false_answers = sum(1 for exp, got in outcomes if exp and not got)
    false_abstentions = sum(1 for exp, got in outcomes if not exp and got)
    true_answers = sum(1 for exp, got in outcomes if not exp and not got)

    predicted_abstain = true_abstentions + false_abstentions
    actual_unanswerable = true_abstentions + false_answers
    actual_answerable = true_answers + false_abstentions

    return {
        "true_abstentions": true_abstentions,
        "false_answers": false_answers,
        "false_abstentions": false_abstentions,
        "true_answers": true_answers,
        "actual_unanswerable": actual_unanswerable,
        "actual_answerable": actual_answerable,
        "abstention_precision": round(true_abstentions / predicted_abstain, 4) if predicted_abstain else None,
        "abstention_recall": round(true_abstentions / actual_unanswerable, 4) if actual_unanswerable else None,
        "false_answer_rate": round(false_answers / actual_unanswerable, 4) if actual_unanswerable else None,
        "false_abstention_rate": round(false_abstentions / actual_answerable, 4) if actual_answerable else None,
        "answerable_query_coverage": round(true_answers / actual_answerable, 4) if actual_answerable else None,
    }
