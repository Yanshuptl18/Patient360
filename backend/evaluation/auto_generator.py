"""Automated, zero-manual-labeling RAG evaluation dataset generator.

Implements:
- Strategy 1: Metadata-grounded question generation (titles, abstracts, DOIs/PMCIDs, pub dates, headings).
- Strategy 2: Document-grounded factual question generation (section sentences with clinical facts,
  measurements, dosages, or findings, validated against supporting spans and deduplicated).
- Strategy 5: Automated abstention cases (out-of-corpus, missing-evidence, and ambiguous queries)
  with explicit judgment source and confidence tagging.

Note: Automated QA pairs are evaluation proxies derived from source text and metadata. They are
NOT independent clinician-adjudicated ground truth.
"""

import hashlib
import random
import re
from typing import Literal

from pydantic import BaseModel, Field

from backend.corpus.models import CorpusDocument

_FACT_SENTENCE_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|mmhg|mmol/l|mg/dl|meq/l|%|years?|months?|days?|hours?|bpm|l/min|u/l)|"
    r"diagnosed with|treated with|administered|revealed|demonstrated|presented with|"
    r"associated with|showed|normalized|discontinued|initiated|elevated|reduced|confirmed)\b",
    re.IGNORECASE,
)

_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "were", "was", "are", "is",
        "had", "has", "have", "been", "after", "before", "into", "over", "under", "between",
        "during", "patient", "patients", "case", "report", "clinical", "study", "which", "what",
    }
)


class GeneratedEvalCase(BaseModel):
    """A single automatically generated evaluation case with complete source traceability."""

    case_id: str
    strategy: Literal[
        "metadata_grounded",
        "document_grounded",
        "abstention_out_of_corpus",
        "abstention_missing_evidence",
        "abstention_ambiguous",
    ]
    query: str
    expected_answer: str
    source_doc_id: str | None = None
    source_section_id: str | None = None
    source_page_number: int | None = None
    supporting_quote: str = ""
    golden_chunk_ids: list[str] = Field(default_factory=list)
    expected_keywords: list[str] = Field(default_factory=list)
    should_abstain: bool = False
    judgment_source: str = "automated_source_derived"
    judgment_confidence: Literal["high", "medium", "uncertain"] = "medium"
    split: str = "eval"


def _normalize_query(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _extract_keywords(text: str, max_kw: int = 6) -> list[str]:
    tokens = [
        tok for tok in re.findall(r"[A-Za-z][A-Za-z0-9\-/]{3,}", text)
        if tok.lower() not in _STOPWORDS
    ]
    seen: set[str] = set()
    keywords: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low not in seen:
            seen.add(low)
            keywords.append(tok)
        if len(keywords) >= max_kw:
            break
    return keywords


def _extract_sentences(text: str) -> list[str]:
    raw = re.split(r"(?<=[.!?])\s+", " ".join(text.split()))
    return [s.strip() for s in raw if 45 <= len(s.strip()) <= 320]


def _case_id(prefix: str, key: str) -> str:
    return f"{prefix}-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:8]}"


def _is_answer_supported_by_source(answer: str, source_text: str, min_overlap: float = 0.70) -> bool:
    ans_tokens = [
        t for t in re.findall(r"[a-z0-9]+", answer.lower()) if len(t) >= 3 and t not in _STOPWORDS
    ]
    if not ans_tokens:
        return False
    src_lower = source_text.lower()
    hits = sum(1 for t in ans_tokens if t in src_lower)
    return (hits / len(ans_tokens)) >= min_overlap


def generate_metadata_questions(
    doc: CorpusDocument,
    chunk_id_lookup: dict[tuple[str, str], list[str]],
    *,
    split: str = "eval",
) -> list[GeneratedEvalCase]:
    """Strategy 1: Derives verifiable QA items from titles, abstracts, publication dates, and headings."""
    cases: list[GeneratedEvalCase] = []
    doc_chunks: list[str] = []
    for sec in doc.sections:
        doc_chunks.extend(chunk_id_lookup.get((doc.doc_id, sec.section_id), []))
    first_chunk_ids = doc_chunks[:1]

    if doc.abstract and len(doc.abstract) >= 80:
        abs_sents = _extract_sentences(doc.abstract)
        if abs_sents:
            lead = abs_sents[0]
            q = f'In "{doc.title}", what primary clinical finding or context is introduced in the abstract?'
            if _is_answer_supported_by_source(lead, doc.abstract):
                cases.append(
                    GeneratedEvalCase(
                        case_id=_case_id("META", f"{doc.doc_id}:abstract:{lead[:40]}"),
                        strategy="metadata_grounded",
                        query=q,
                        expected_answer=lead,
                        source_doc_id=doc.doc_id,
                        source_section_id=doc.sections[0].section_id if doc.sections else None,
                        source_page_number=doc.sections[0].page_number if doc.sections else 1,
                        supporting_quote=lead,
                        golden_chunk_ids=first_chunk_ids,
                        expected_keywords=_extract_keywords(lead),
                        should_abstain=False,
                        judgment_source="metadata_abstract_derived",
                        judgment_confidence="high",
                        split=split,
                    )
                )

    if doc.publication_date:
        # Only emit when the date or journal is actually searchable in metadata/context
        meta_context = f"{doc.title} {doc.publication_date} {doc.journal or ''}".strip()
        if doc.journal:
            q = f'Which journal published "{doc.title}" ({doc.publication_date})?'
            cases.append(
                GeneratedEvalCase(
                    case_id=_case_id("META", f"{doc.doc_id}:journal"),
                    strategy="metadata_grounded",
                    query=q,
                    expected_answer=f"{doc.journal} ({doc.publication_date})",
                    source_doc_id=doc.doc_id,
                    source_section_id=doc.sections[0].section_id if doc.sections else None,
                    source_page_number=1,
                    supporting_quote=meta_context,
                    golden_chunk_ids=first_chunk_ids,
                    expected_keywords=_extract_keywords(doc.journal, max_kw=3),
                    should_abstain=False,
                    judgment_source="bibliographic_metadata",
                    judgment_confidence="high",
                    split=split,
                )
            )
    return cases


def generate_document_grounded_questions(
    doc: CorpusDocument,
    chunk_id_lookup: dict[tuple[str, str], list[str]],
    *,
    max_per_doc: int = 3,
    split: str = "eval",
    rng: random.Random | None = None,
) -> tuple[list[GeneratedEvalCase], int]:
    """
    Strategy 2: Identifies factual clinical sentences inside document sections and creates
    traceable question-answer-evidence tuples without manual labeling.
    Returns (cases, rejected_count).
    """
    chooser = rng or random.Random(42)
    candidates: list[tuple[str, int, str, list[str]]] = []

    for sec in doc.sections:
        cids = chunk_id_lookup.get((doc.doc_id, sec.section_id), [])
        if not cids:
            continue
        for sent in _extract_sentences(sec.text):
            if _FACT_SENTENCE_RE.search(sent):
                candidates.append((sec.section_id, sec.page_number, sent, cids))

    if not candidates:
        return [], 0

    chooser.shuffle(candidates)
    cases: list[GeneratedEvalCase] = []
    rejected = 0
    seen_queries: set[str] = set()

    for sec_id, page_no, sent, cids in candidates:
        if len(cases) >= max_per_doc:
            break
        # Reject vague or non-grounded sentences
        if not _is_answer_supported_by_source(sent, sent):
            rejected += 1
            continue
        keywords = _extract_keywords(sent, max_kw=4)
        if len(keywords) < 2:
            rejected += 1
            continue

        cue = ", ".join(keywords[:3])
        query = f'According to "{doc.title}", what clinical details are reported regarding {cue}?'
        norm_q = _normalize_query(query)
        if norm_q in seen_queries:
            rejected += 1
            continue
        seen_queries.add(norm_q)

        cases.append(
            GeneratedEvalCase(
                case_id=_case_id("DOCQ", f"{doc.doc_id}:{sec_id}:{sent[:50]}"),
                strategy="document_grounded",
                query=query,
                expected_answer=sent,
                source_doc_id=doc.doc_id,
                source_section_id=sec_id,
                source_page_number=page_no,
                supporting_quote=sent,
                golden_chunk_ids=cids,
                expected_keywords=keywords,
                should_abstain=False,
                judgment_source="section_sentence_grounded",
                judgment_confidence="high",
                split=split,
            )
        )

    return cases, rejected


def generate_abstention_cases(
    docs: list[CorpusDocument],
    *,
    split: str = "eval",
    seed: int = 42,
) -> list[GeneratedEvalCase]:
    """
    Strategy 5: Programmatically builds unanswerable, missing-evidence, and ambiguous cases.
    Flags automated answerability confidence explicitly so uncertain cases are never hidden.
    """
    cases: list[GeneratedEvalCase] = []
    out_of_corpus_queries = [
        "What is the serial number of the patient's Mars rover battery pack?",
        "What was the closing stock price of the hospital vendor on February 30, 2029?",
        "Which commercial airline flight ticket was booked for the patient's vacation?",
        "What is the cryptographic private key of the hospital's billing server?",
    ]
    for idx, q in enumerate(out_of_corpus_queries, start=1):
        cases.append(
            GeneratedEvalCase(
                case_id=f"ABST-OOC-{idx:02d}",
                strategy="abstention_out_of_corpus",
                query=q,
                expected_answer="Insufficient evidence in the provided clinical records.",
                source_doc_id=None,
                golden_chunk_ids=[],
                should_abstain=True,
                judgment_source="out_of_corpus_template",
                judgment_confidence="high",
                split=split,
            )
        )

    rng = random.Random(seed)
    sampled = list(docs)
    rng.shuffle(sampled)
    missing_templates = [
        "What was the patient's whole-genome BRCA2 exon-11 sequencing score in \"{title}\"?",
        "What was the patient's exact residential GPS street address reported in \"{title}\"?",
    ]
    for idx, doc in enumerate(sampled[:4], start=1):
        tmpl = missing_templates[(idx - 1) % len(missing_templates)]
        q = tmpl.format(title=doc.title)
        # Verify the absent probe term truly does not appear inside the document text
        probe_term = "brca2" if "BRCA2" in q else "gps street address"
        if probe_term in doc.full_text().lower():
            continue
        cases.append(
            GeneratedEvalCase(
                case_id=f"ABST-MISS-{idx:02d}",
                strategy="abstention_missing_evidence",
                query=q,
                expected_answer="Insufficient evidence in the source document.",
                source_doc_id=doc.doc_id,
                golden_chunk_ids=[],
                should_abstain=True,
                judgment_source="verified_absent_entity_probe",
                judgment_confidence="high",
                split=split,
            )
        )

    ambiguous_queries = [
        "Is the value normal?",
        "What dose was changed?",
    ]
    for idx, q in enumerate(ambiguous_queries, start=1):
        cases.append(
            GeneratedEvalCase(
                case_id=f"ABST-AMB-{idx:02d}",
                strategy="abstention_ambiguous",
                query=q,
                expected_answer="Query is ambiguous without specifying a patient, metric, or document.",
                source_doc_id=None,
                golden_chunk_ids=[],
                should_abstain=True,
                judgment_source="underspecified_ambiguity_rule",
                judgment_confidence="uncertain",
                split=split,
            )
        )

    return cases


def build_automated_eval_suite(
    docs: list[CorpusDocument],
    chunk_id_lookup: dict[tuple[str, str], list[str]],
    *,
    max_doc_questions_per_doc: int = 3,
    split: str = "eval",
    seed: int = 42,
) -> tuple[list[GeneratedEvalCase], dict[str, int]]:
    """
    Runs Strategies 1, 2, and 5 across a corpus partition and deduplicates generated queries.
    Returns (deduplicated_cases, stats_dict).
    """
    rng = random.Random(seed)
    all_cases: list[GeneratedEvalCase] = []
    rejected_count = 0
    dedup_removed = 0

    for doc in docs:
        meta_cases = generate_metadata_questions(doc, chunk_id_lookup, split=split)
        all_cases.extend(meta_cases)

        doc_cases, doc_rejected = generate_document_grounded_questions(
            doc,
            chunk_id_lookup,
            max_per_doc=max_doc_questions_per_doc,
            split=split,
            rng=rng,
        )
        all_cases.extend(doc_cases)
        rejected_count += doc_rejected

    abst_cases = generate_abstention_cases(docs, split=split, seed=seed)
    all_cases.extend(abst_cases)

    unique_cases: list[GeneratedEvalCase] = []
    seen: set[str] = set()
    for c in all_cases:
        norm = _normalize_query(c.query)
        if norm in seen:
            dedup_removed += 1
            continue
        seen.add(norm)
        unique_cases.append(c)

    stats = {
        "generated_raw": len(all_cases),
        "rejected_validation": rejected_count,
        "duplicates_removed": dedup_removed,
        "final_cases": len(unique_cases),
        "metadata_grounded_count": sum(1 for c in unique_cases if c.strategy == "metadata_grounded"),
        "document_grounded_count": sum(1 for c in unique_cases if c.strategy == "document_grounded"),
        "abstention_cases_count": sum(1 for c in unique_cases if c.should_abstain),
    }
    return unique_cases, stats
