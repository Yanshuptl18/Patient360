"""Edge-case unit tests for OCR extraction, encrypted PDFs, timeouts, and health probe."""

import io
import sys
import types

import pymupdf
import pytest
from PIL import Image

from backend.core.exceptions import Patient360Exception
from backend.ingestion.extractor import extract_pages_from_pdf
from backend.ingestion.ocr import extract_text_with_ocr_status, get_ocr_health


def _make_image_pdf_bytes() -> bytes:
    img = Image.new("RGB", (300, 200), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    page.insert_image(pymupdf.Rect(0, 0, 300, 200), stream=buf.getvalue())
    data = bytes(doc.tobytes())
    doc.close()
    return data


def test_empty_pdf_payload_rejected() -> None:
    with pytest.raises(Patient360Exception) as exc_info:
        extract_pages_from_pdf(b"")
    assert exc_info.value.code == "EMPTY_PAYLOAD"


def test_corrupted_pdf_payload_rejected() -> None:
    with pytest.raises(Patient360Exception) as exc_info:
        extract_pages_from_pdf(b"%PDF-1.4 totally broken bytes %%%")
    assert exc_info.value.code == "PDF_PARSING_FAILED"


def test_password_protected_pdf_rejected() -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Protected clinical note")
    encrypted = doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="secret-user",
        owner_pw="secret-owner",
    )
    doc.close()

    with pytest.raises(Patient360Exception) as exc_info:
        extract_pages_from_pdf(bytes(encrypted))
    assert exc_info.value.code == "PDF_ENCRYPTED"
    assert exc_info.value.status_code == 400


def test_ocr_timeout_returns_safe_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("backend.ingestion.ocr.get_tesseract_cmd", lambda: "/usr/bin/tesseract")

    fake_pytess = types.ModuleType("pytesseract")
    fake_pytess.pytesseract = types.SimpleNamespace(tesseract_cmd="")  # type: ignore[attr-defined]
    fake_pytess.Output = types.SimpleNamespace(DICT="dict")  # type: ignore[attr-defined]

    def _timeout(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Tesseract process timeout")

    fake_pytess.image_to_data = _timeout  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pytesseract", fake_pytess)

    pdf = pymupdf.open(stream=_make_image_pdf_bytes(), filetype="pdf")
    try:
        text, conf, req_human, blocks, ocr_status = extract_text_with_ocr_status(pdf[0], 1, timeout_seconds=1)
    finally:
        pdf.close()

    assert text == ""
    assert conf == 0.0
    assert req_human is True
    assert blocks == []
    assert ocr_status == "timeout"


def test_ocr_health_when_binary_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("backend.ingestion.ocr.get_tesseract_cmd", lambda: None)
    ok, latency, msg = get_ocr_health()
    assert ok is False
    assert latency >= 1
    assert "not installed" in msg.lower()
