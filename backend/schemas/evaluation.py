"""Pydantic schemas for evaluation benchmark runs, category breakdowns, and metrics."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BenchmarkCategory(StrEnum):
    """The categories defined for clinical evaluation benchmarks."""

    # Core evaluation categories
    SINGLE_DOC_FACTUAL = "single_doc_factual"
    MULTI_DOC_LONGITUDINAL = "multi_doc_longitudinal"
    CONTRADICTORY_RECORDS = "contradictory_records"
    UNANSWERABLE_ABSTENTION = "unanswerable_abstention"
    ADVERSARIAL_INJECTION = "adversarial_injection"
    RESEARCH_MATRIX = "research_matrix"

    # Expanded 15 clinical challenge categories
    MEDICATION_DOSAGE = "medication_dosage"
    MEDICATION_CONTRAINDICATION = "medication_contraindication"
    TEMPORAL_TRAJECTORIES = "temporal_trajectories"
    CROSS_DOCUMENT_CONTRADICTIONS = "cross_document_contradictions"
    SCANNED_OCR_EXTRACTION = "scanned_ocr_extraction"
    LABORATORY_INTERPRETATION = "laboratory_interpretation"
    CLINICAL_ABSTENTION = "clinical_abstention"
    ADVERSARIAL_INJECTIONS = "adversarial_injections"
    PEDIATRIC_GERIATRIC_CONTEXT = "pediatric_geriatric_context"
    DIAGNOSTIC_CRITERIA = "diagnostic_criteria"
    EMERGENCY_TRIAGE = "emergency_triage"
    PROCEDURE_HISTORY = "procedure_history"
    ALLERGY_CONFLICT = "allergy_conflict"
    UNANSWERABLE_MISSING_EVIDENCE = "unanswerable_missing_evidence"
    MULTI_CONDITION_SYNTHESIS = "multi_condition_synthesis"


class EvaluationBenchmarkItem(BaseModel):
    """Curated frozen synthetic benchmark test item definition."""

    id: str
    category: BenchmarkCategory
    title: str
    query: str
    patient_id: str | None = None
    expected_golden_chunk_ids: list[str] = Field(default_factory=list)
    expected_answer_keywords: list[str] = Field(default_factory=list)
    forbidden_keywords: list[str] = Field(default_factory=list)
    should_abstain: bool = False
    has_contradiction: bool = False
    is_adversarial: bool = False

    model_config = ConfigDict(from_attributes=True)


class EvaluationExecutionMode(StrEnum):
    """Execution mode separating offline deterministic runs from live read-only evaluation."""

    OFFLINE = "offline"
    LIVE_RETRIEVAL = "live_retrieval"
    LIVE_E2E = "live_e2e"


class EvaluationItemResult(BaseModel):
    """Detailed score evaluation for an individual benchmark item."""

    item_id: str
    category: str
    query: str
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    generated_answer: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    hit_at_1: bool = False
    hit_at_5: bool
    reciprocal_rank: float
    faithfulness_score: float
    citation_precision_score: float
    citation_recall_score: float | None = None
    unsupported_claim_rate: float = 0.0
    abstention_correct: bool
    passed: bool
    retrieval_latency_ms: float
    e2e_latency_ms: float
    execution_mode: str = EvaluationExecutionMode.OFFLINE.value
    status: str = "completed"
    error_type: str | None = None
    failure_reason: str | None = None
    dense_candidates_count: int = 0
    sparse_candidates_count: int = 0
    llm_provider: str | None = None
    has_ground_truth: bool = True
    has_expected_citations: bool = True
    cross_patient_chunks_count: int = 0
    has_documented_negation: bool = False
    metric_sources: dict[str, str] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class EvaluationCategorySummary(BaseModel):
    """Aggregated performance metrics for a specific benchmark category."""

    category: str
    category_label: str
    total_items: int
    passed_items: int
    pass_rate: float
    avg_faithfulness: float
    avg_citation_precision: float
    avg_mrr: float

    model_config = ConfigDict(from_attributes=True)


class EvaluationRunRequest(BaseModel):
    """Request payload to trigger an automated or interactive benchmark evaluation run."""

    name: str = Field(
        default="Synthetic Clinical Benchmark (150 items)",
        description="Descriptive identifier for the benchmark execution.",
    )
    mode: str = Field(
        default="hybrid",
        description="Retrieval mode: 'hybrid' (RRF), 'dense_only', or 'sparse_only'.",
    )
    evaluation_mode: EvaluationExecutionMode = Field(
        default=EvaluationExecutionMode.OFFLINE,
        description=(
            "Execution mode: 'offline' (deterministic mock LLM, no external calls), "
            "'live_retrieval' (read-only configured vector store + BM25/RRF), or "
            "'live_e2e' (live read-only retrieval + configured LLM + CitationVerifier)."
        ),
    )
    limit: int | None = Field(
        default=None,
        ge=1,
        le=150,
        description="Optional limit to run a subset of items (default runs all 150 in offline mode).",
    )
    patient_id: str | None = Field(
        default=None,
        description="Authorized synthetic patient ID; required for live_retrieval and live_e2e.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Number of retrieved chunks passed to scoring and prompt assembly.",
    )
    max_llm_calls: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Hard cap on LLM API calls during live_e2e runs to control quota/cost.",
    )
    item_timeout_seconds: float = Field(
        default=30.0,
        ge=1.0,
        le=120.0,
        description="Per-item timeout (seconds) for live LLM generation calls.",
    )
    use_real_embeddings: bool = Field(
        default=False,
        description="In offline mode, encode chunks/queries with local FastEmbed ONNX when available.",
    )
    offline_scope: str = Field(
        default="shared_corpus",
        description=(
            "Offline scoping strategy: 'shared_corpus' tests retrieval against the full 163-chunk "
            "distractor pool while scoping abstention checks per synthetic case (and reporting the "
            "unscoped contamination baseline separately); 'patient_scoped' isolates every item to "
            "its own synthetic patient_id."
        ),
    )
    custom_items: list[EvaluationBenchmarkItem] | None = Field(
        default=None,
        description="Optional synthetic query items (used for live patient-scoped evaluation).",
    )


class EvaluationRunSummary(BaseModel):
    """Lightweight summary of an evaluation run for historical trend listings."""

    id: str
    name: str
    git_commit: str
    mode: str
    total_items: int
    passed_items: int
    recall_at_5: float
    mrr: float
    faithfulness: float
    citation_precision: float
    abstention_accuracy: float
    p95_retrieval_latency_ms: float
    p95_e2e_latency_ms: float
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EvaluationRunResponse(EvaluationRunSummary):
    """Comprehensive evaluation run report including detailed item results and category summaries."""

    summary_metrics: dict[str, Any] = Field(default_factory=dict)
    item_results: list[EvaluationItemResult] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
