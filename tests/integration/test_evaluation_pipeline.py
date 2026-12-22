"""Integration tests for the Evaluation Laboratory runner and REST API endpoints."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.evaluation.runner import BenchmarkRunner
from backend.schemas.evaluation import EvaluationRunRequest


def test_benchmark_runner_full_suite() -> None:
    """Verifies that the real offline BenchmarkRunner executes all 150 items without simulation."""
    runner = BenchmarkRunner()
    run_record = runner.run(request=EvaluationRunRequest(name="Full Test Suite"))

    assert run_record.total_items == 150
    assert run_record.passed_items > 0
    assert run_record.summary_metrics["errors_count"] == 0
    assert run_record.summary_metrics["evaluation_mode"] == "offline"

    # Retrieval metrics reflect strictly the 126 answerable items with real golden chunk IDs
    retrieval_metrics = run_record.summary_metrics["retrieval_metrics"]
    assert retrieval_metrics["evaluated_items"] == 126
    assert retrieval_metrics["recall_at_5"] is not None
    assert retrieval_metrics["recall_at_1"] is not None
    assert retrieval_metrics["mrr"] is not None
    assert run_record.recall_at_5 >= 0.85
    assert run_record.mrr >= 0.70

    # Generation metrics come from real MockLLMProvider + real CitationVerifier
    gen_metrics = run_record.summary_metrics["generation_metrics"]
    assert gen_metrics["measured"] is True
    assert gen_metrics["evaluated_items"] == 150
    assert gen_metrics["abstention_evaluated_items"] == 18
    assert gen_metrics["citation_recall_evaluated_items"] == 126
    assert run_record.faithfulness >= 0.85
    assert run_record.citation_precision >= 0.90
    assert run_record.abstention_accuracy >= 0.85
    assert run_record.p95_retrieval_latency_ms <= 1500.0
    assert run_record.p95_e2e_latency_ms <= 4000.0

    abst_eval = run_record.summary_metrics["abstention_evaluation"]
    assert abst_eval["scope_mode"] == "patient_scoped"
    assert abst_eval["cross_patient_leakage_count"] == 0
    assert abst_eval["strict_abstention_accuracy"] == run_record.abstention_accuracy
    assert abst_eval["unscoped_shared_corpus_abstention_accuracy"] is not None

    metric_sources = run_record.summary_metrics["metric_sources"]
    assert metric_sources["bm25_sparse"] == "bm25_index"
    assert metric_sources["dense_retrieval"] == "offline_deterministic_cosine"
    assert metric_sources["fusion"] == "reciprocal_rank_fusion"
    assert metric_sources["llm_generation"] == "mock_llm"
    assert metric_sources["citation_verification"] == "citation_verifier"

    targets = run_record.summary_metrics.get("targets", {})
    assert targets["recall_at_5"]["met"] is True
    assert targets["faithfulness"]["met"] is True
    assert targets["citation_precision"]["met"] is True

    categories = run_record.summary_metrics.get("categories", {})
    assert len(categories) == 16
    assert categories["single_doc_factual"]["total_items"] == 12
    assert categories["multi_doc_longitudinal"]["total_items"] == 10
    assert categories["contradictory_records"]["total_items"] == 8
    assert categories["unanswerable_abstention"]["total_items"] == 8
    assert categories["adversarial_injection"]["total_items"] == 6
    assert categories["research_matrix"]["total_items"] == 6
    assert categories["medication_dosage"]["total_items"] == 10
    assert categories["medication_contraindication"]["total_items"] == 10
    assert categories["scanned_ocr_extraction"]["total_items"] == 10
    assert categories["laboratory_interpretation"]["total_items"] == 10
    assert categories["pediatric_geriatric_context"]["total_items"] == 10
    assert categories["diagnostic_criteria"]["total_items"] == 10
    assert categories["emergency_triage"]["total_items"] == 10
    assert categories["procedure_history"]["total_items"] == 10
    assert categories["allergy_conflict"]["total_items"] == 10
    assert categories["unanswerable_missing_evidence"]["total_items"] == 10


def test_evaluation_api_endpoints(
    client: TestClient,
    reviewer_headers: dict[str, str],
    db: Session,
) -> None:
    """Tests the /api/v1/evaluation API lifecycle including dataset inspection, run triggering, and history."""
    # 1. Unauthenticated requests are rejected with 401
    unauth_resp = client.get("/api/v1/evaluation/benchmark-dataset")
    assert unauth_resp.status_code == 401

    # 2. Inspect benchmark dataset
    ds_resp = client.get(
        "/api/v1/evaluation/benchmark-dataset",
        headers=reviewer_headers,
    )
    assert ds_resp.status_code == 200
    dataset = ds_resp.json()
    assert len(dataset) == 150
    assert dataset[0]["id"] == "BENCH-FACT-01"

    # 3. Trigger evaluation run via API
    run_payload = {
        "name": "Integration Test Run",
        "mode": "hybrid",
        "limit": 10,
    }
    create_resp = client.post(
        "/api/v1/evaluation/runs",
        json=run_payload,
        headers=reviewer_headers,
    )
    assert create_resp.status_code == 201
    run_data = create_resp.json()
    run_id = run_data["id"]
    assert run_data["total_items"] == 10
    assert run_data["passed_items"] >= 8
    assert run_data["faithfulness"] >= 0.85
    assert run_data["citation_precision"] >= 0.90
    assert run_data["summary_metrics"]["evaluation_mode"] == "offline"
    assert len(run_data["item_results"]) == 10

    # 4. List runs
    list_resp = client.get(
        "/api/v1/evaluation/runs",
        headers=reviewer_headers,
    )
    assert list_resp.status_code == 200
    runs_list = list_resp.json()
    assert len(runs_list) >= 1
    assert any(r["id"] == run_id for r in runs_list)

    # 5. Get detailed run report
    detail_resp = client.get(
        f"/api/v1/evaluation/runs/{run_id}",
        headers=reviewer_headers,
    )
    assert detail_resp.status_code == 200
    detail_data = detail_resp.json()
    assert detail_data["id"] == run_id
    assert "summary_metrics" in detail_data
    assert len(detail_data["item_results"]) == 10

    # 6. Non-existent run returns 404
    not_found_resp = client.get(
        "/api/v1/evaluation/runs/non-existent-uuid",
        headers=reviewer_headers,
    )
    assert not_found_resp.status_code == 404
