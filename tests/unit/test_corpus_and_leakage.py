"""Unit tests for real-world corpus licensing, SSRF protection, leakage prevention, and auto-eval metrics."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from backend.corpus.loader import (
    assert_allowed_source_url,
    check_llm_transfer_allowed,
    classify_jats_license,
    load_corpus_manifest,
    parse_pmc_article_xml,
    save_corpus_manifest,
)
from backend.corpus.models import CorpusDocument, CorpusManifest, CorpusSection, CorpusTier
from backend.evaluation.auto_generator import build_automated_eval_suite
from backend.evaluation.leakage import split_documents_leakage_free, verify_no_leakage
from backend.evaluation.metrics import (
    calculate_abstention_metrics,
    calculate_answer_relevance,
    calculate_completeness,
    calculate_ndcg_at_k,
    calculate_precision_at_k,
)


def _sample_doc(idx: int, title: str, text: str, tier: CorpusTier = CorpusTier.PUBLIC_RESEARCH) -> CorpusDocument:
    return CorpusDocument(
        doc_id=f"DOC-{idx}",
        dataset_name="Test Corpus",
        source_url=f"https://pmc.ncbi.nlm.nih.gov/articles/PMC{1000 + idx}/",
        license="CC-BY-4.0",
        checksum_sha256=f"{idx:064x}",
        publication_date="2024-05-01",
        journal="Open Medicine Journal",
        corpus_tier=tier,
        allow_external_llm=(tier != CorpusTier.PRIVATE_CLINICAL),
        title=title,
        abstract=text,
        sections=[
            CorpusSection(
                section_id=f"DOC-{idx}_S1",
                heading="Case Presentation",
                page_number=1,
                text=text,
            )
        ],
    )


def test_ssrf_guard_allows_only_official_ncbi_hosts() -> None:
    assert assert_allowed_source_url("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi")
    with pytest.raises(ValueError, match="Disallowed corpus fetch host"):
        assert_allowed_source_url("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(ValueError, match="Disallowed corpus fetch host"):
        assert_allowed_source_url("https://evil.example.com/scrape")


def test_license_gate_accepts_ccby_and_rejects_restricted_licenses() -> None:
    ok, label = classify_jats_license("https://creativecommons.org/licenses/by/4.0/ CC BY 4.0")
    assert ok is True and label == "CC-BY-4.0"

    ok0, label0 = classify_jats_license("https://creativecommons.org/publicdomain/zero/1.0/ CC0")
    assert ok0 is True and label0 == "CC0"

    nc_ok, _ = classify_jats_license("https://creativecommons.org/licenses/by-nc/4.0/")
    assert nc_ok is False

    nd_ok, _ = classify_jats_license("https://creativecommons.org/licenses/by-nd/4.0/")
    assert nd_ok is False

    empty_ok, _ = classify_jats_license("")
    assert empty_ok is False


def test_private_clinical_doc_blocked_from_external_llm() -> None:
    doc = _sample_doc(1, "Private Note", "Restricted clinical content with elevated troponin 120 mg/dL.", CorpusTier.PRIVATE_CLINICAL)
    with pytest.raises(PermissionError, match="not permitted"):
        check_llm_transfer_allowed(doc)


def test_parse_pmc_xml_enforces_pmcid_and_license() -> None:
    xml_ok = """
    <article>
      <front>
        <journal-meta><journal-title>BMJ Open Test</journal-title></journal-meta>
        <article-meta>
          <article-id pub-id-type="pmcid">PMC9999999</article-id>
          <article-id pub-id-type="doi">10.1000/test</article-id>
          <title-group><article-title>Sample Hypertension Case Report</article-title></title-group>
          <pub-date><year>2025</year><month>04</month><day>10</day></pub-date>
          <permissions>
            <license><license-p>https://creativecommons.org/licenses/by/4.0/ Open access.</license-p></license>
          </permissions>
          <abstract><p>A patient presented with blood pressure 180/110 mmHg and was treated with lisinopril 20 mg daily.</p></abstract>
        </article-meta>
      </front>
      <body>
        <sec><title>Case</title><p>Follow-up at 3 months showed blood pressure normalized to 124/78 mmHg after adherence counseling.</p></sec>
      </body>
    </article>
    """
    doc, reason = parse_pmc_article_xml(ET.fromstring(xml_ok))
    assert reason is None
    assert doc is not None
    assert doc.doc_id == "PMC9999999"
    assert doc.license == "CC-BY-4.0"
    assert doc.publication_date == "2025-04-10"

    xml_nc = xml_ok.replace("licenses/by/4.0/", "licenses/by-nc/4.0/")
    rejected, rej_reason = parse_pmc_article_xml(ET.fromstring(xml_nc))
    assert rejected is None
    assert rej_reason is not None and "rejected_restricted_license" in rej_reason


def test_manifest_hash_tampering_detected(tmp_path: Path) -> None:
    from backend.corpus.loader import compute_manifest_hash

    docs = [_sample_doc(1, "Case A", "Blood pressure was 140/90 mmHg and eGFR was 55 mL/min.")]
    manifest = CorpusManifest(
        dataset_name="Test",
        corpus_tier=CorpusTier.PUBLIC_RESEARCH,
        corpus_hash_sha256=compute_manifest_hash(docs),
        source_policy_id="pmc_oa_ccby",
        document_count=1,
        documents=docs,
    )
    path = tmp_path / "manifest.json"
    save_corpus_manifest(manifest, path)
    loaded = load_corpus_manifest(path)
    assert loaded.document_count == 1

    tampered = json.loads(path.read_text(encoding="utf-8"))
    tampered["documents"][0]["checksum_sha256"] = "f" * 64
    path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch"):
        load_corpus_manifest(path)


def test_leakage_free_split_and_auto_generator() -> None:
    docs = [
        _sample_doc(1, "Case One", "Patient presented with blood pressure 170/100 mmHg and started amlodipine 5 mg daily."),
        _sample_doc(1, "Case One", "Duplicate copy should be removed before splitting."),
        _sample_doc(2, "Case Two", "Laboratory testing revealed serum potassium 5.6 mEq/L and creatinine 2.1 mg/dL."),
        _sample_doc(3, "Case Three", "Treatment with dapagliflozin 10 mg daily reduced proteinuria by 35% over 6 months."),
        _sample_doc(4, "Case Four", "Echocardiography demonstrated left ventricular ejection fraction of 38% at baseline."),
    ]
    split = split_documents_leakage_free(docs, train_ratio=0.0, dev_ratio=0.25, eval_ratio=0.75, seed=7)
    audit = verify_no_leakage(split)
    assert audit["duplicates_removed"] == 1
    assert audit["cross_split_doc_overlap"] == 0
    assert audit["cross_split_checksum_overlap"] == 0
    assert audit["cross_split_section_overlap"] == 0

    lookup = {(d.doc_id, d.sections[0].section_id): [f"{d.doc_id}::chunk0"] for d in split.eval}
    cases, stats = build_automated_eval_suite(split.eval, lookup, max_doc_questions_per_doc=2, seed=7)
    assert stats["final_cases"] == len(cases)
    assert stats["metadata_grounded_count"] > 0
    assert stats["document_grounded_count"] > 0
    assert stats["abstention_cases_count"] > 0


def test_new_evaluation_metrics_exact_math() -> None:
    assert calculate_precision_at_k(["c1", "c2", "c3", "c4"], ["c1", "c3"], k=4) == 0.5
    assert calculate_ndcg_at_k(["c1", "c2"], ["c1"], k=10) == 1.0
    assert calculate_ndcg_at_k(["c9", "c1"], ["c1"], k=10) == pytest.approx(1.0 / 1.5849625, rel=1e-3)
    assert calculate_answer_relevance("blood pressure lisinopril", "Lisinopril lowered blood pressure.") == 1.0
    assert calculate_completeness("Started metformin 500 mg.", ["metformin", "500"]) == 1.0

    ab = calculate_abstention_metrics([(True, True), (True, False), (False, False), (False, True)])
    assert ab["abstention_precision"] == 0.5
    assert ab["abstention_recall"] == 0.5
    assert ab["false_answer_rate"] == 0.5
    assert ab["false_abstention_rate"] == 0.5
    assert ab["answerable_query_coverage"] == 0.5
