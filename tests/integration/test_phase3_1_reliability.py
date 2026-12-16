"""Phase 3.1 regression tests for MockLLM abstention, ingestion response schema, and OCR safety."""

import io
from datetime import date
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from backend.ingestion.extractor import extract_pages_from_pdf
from backend.models.patient import Patient
from backend.rag.llm import ABSTENTION_MESSAGE, MockLLMProvider


def _make_text_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(pymupdf.Rect(50, 50, 545, 780), text, fontsize=11)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _make_scanned_pdf_bytes() -> bytes:
    img = Image.new("RGB", (400, 300), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), "Scanned Lab Result: HbA1c 7.1%", fill=(0, 0, 0))
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")

    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    page.insert_image(pymupdf.Rect(0, 0, 400, 300), stream=img_buf.getvalue())
    pdf_bytes = bytes(doc.tobytes())
    doc.close()
    return pdf_bytes


def test_mock_llm_abstains_on_contractions_and_unsupported_queries() -> None:
    """MockLLMProvider must ignore <2-char tokens and contractions, abstaining on unsupported queries."""
    provider = MockLLMProvider()
    prompt = (
        "<<<UNTRUSTED_DOCUMENT_CONTENT [Doc: doc-1, Page: 1]>>>\n"
        "Patient Eleanor Vance has HbA1c of 6.8% on Metformin 500 mg BID.\n"
        "<<<END_UNTRUSTED_DOCUMENT_CONTENT>>>\n\n"
        "Clinical Inquiry: What is the patient's Mars rover serial number?"
    )
    resp = provider.generate_answer(prompt=prompt, system_prompt="Be grounded.")
    assert resp.content == ABSTENTION_MESSAGE

    # Supported query with contraction still succeeds
    supported_prompt = (
        "<<<UNTRUSTED_DOCUMENT_CONTENT [Doc: doc-1, Page: 1]>>>\n"
        "Patient Eleanor Vance has HbA1c of 6.8% on Metformin 500 mg BID.\n"
        "<<<END_UNTRUSTED_DOCUMENT_CONTENT>>>\n\n"
        "Clinical Inquiry: What is the patient's HbA1c?"
    )
    ok_resp = provider.generate_answer(prompt=supported_prompt, system_prompt="Be grounded.")
    assert "6.8%" in ok_resp.content
    assert "[Doc: doc-1, Page: 1]" in ok_resp.content


def test_document_ingest_endpoint_returns_populated_counts(
    client: TestClient,
    db: Session,
    admin_headers: dict[str, str],
) -> None:
    """POST /api/v1/documents/{id}/ingest returns populated chunk_count, total_tokens, and pages_processed."""
    patient = Patient(
        mrn_synthetic="SYNTH-P31-INGEST",
        first_name="Phase",
        last_name="IngestTest",
        date_of_birth=date(1975, 5, 10),
        gender="female",
        primary_condition="Synthetic Hypertension",
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)

    pdf_bytes = _make_text_pdf_bytes(
        "SYNTHETIC CLINICAL NOTE\nBlood pressure 128/80 mmHg. Continue Lisinopril 10 mg daily."
    )
    up = client.post(
        "/api/v1/documents/upload",
        headers=admin_headers,
        data={"patient_id": patient.id, "title": "Phase 3.1 Ingest Check", "doc_type": "patient_record"},
        files={"file": ("phase31.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 202
    doc_id = up.json()["document_id"]

    ing = client.post(f"/api/v1/documents/{doc_id}/ingest", headers=admin_headers)
    assert ing.status_code == 200
    body = ing.json()
    assert body["document_id"] == doc_id
    assert body["status"] == "completed"
    assert isinstance(body["chunk_count"], int) and body["chunk_count"] >= 1
    assert isinstance(body["total_tokens"], int) and body["total_tokens"] >= 1
    assert isinstance(body["pages_processed"], int) and body["pages_processed"] == 1


def test_scanned_pdf_without_tesseract_never_fabricates_text_or_confidence() -> None:
    """When Tesseract is unavailable, scanned pages return empty text, 0.0 confidence, and require verification."""
    scanned_bytes = _make_scanned_pdf_bytes()
    with patch("backend.ingestion.ocr.get_tesseract_cmd", return_value=None):
        pages = extract_pages_from_pdf(scanned_bytes)

    assert len(pages) == 1
    assert pages[0].is_ocr is True
    assert pages[0].text == ""
    assert pages[0].ocr_confidence == 0.0
    assert pages[0].requires_human_verification is True
    assert "[Scanned Document Page" not in pages[0].text

    # Normal text-based PDF extraction remains unaffected
    text_bytes = _make_text_pdf_bytes("Native digital clinical summary: Creatinine 1.0 mg/dL.")
    with patch("backend.ingestion.ocr.get_tesseract_cmd", return_value=None):
        text_pages = extract_pages_from_pdf(text_bytes)

    assert len(text_pages) == 1
    assert text_pages[0].is_ocr is False
    assert "Creatinine 1.0 mg/dL" in text_pages[0].text
    assert text_pages[0].requires_human_verification is False
