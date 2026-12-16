# Patient360 — Phase 3.1 Backend Reliability Cleanup Report

**Date:** 2026-12-16  
**Project Root:** `E:\project\Patient360`  
**Branch:** `fix-workspaces-test` (no Git history modified, no database schemas/migrations modified, no frontend changes, no pushes/deploys)

---

## 1. Mock LLM Abstention Fix (`backend/rag/llm.py`)

- **Root Cause:** `MockLLMProvider.generate_answer()` tokenized queries with `re.findall(r"[a-z0-9\-]+", query)`, which split contractions like `"patient's"` into `"patient"` and `"s"`. The single-character token `"s"` then matched virtually every retrieved clinical passage via `"s" in content_lower`, suppressing abstention on unsupported questions.
- **Fix Applied:**
  - Normalized contractions/possessives (`re.sub(r"['’](?:s|re|ve|ll|d|t|m)\b", "", query)`) prior to tokenization.
  - Filtered out tokens shorter than 2 characters (`if len(tok) >= 2`).
  - Left `OllamaLLMProvider` and `GeminiLLMProvider` completely untouched.
- **Regression Test:** `test_mock_llm_abstains_on_contractions_and_unsupported_queries` confirms `"What is the patient's Mars rover serial number?"` returns `ABSTENTION_MESSAGE`, while `"What is the patient's HbA1c?"` continues returning grounded citations.

---

## 2. Document Ingestion Response Investigation (`backend/schemas/chunk.py`, `backend/ingestion/service.py`)

- **Finding:** Inspected `backend/api/v1/documents.py` (`/ingest`), `backend/schemas/chunk.py` (`IngestionResponse`), `backend/ingestion/service.py` (`ingest_document`), `frontend/src/types/index.ts`, and `tests/integration/test_ingestion.py`.
  - The canonical API contract uses `chunk_count`, `total_tokens`, `pages_processed`, `status`, `document_id`, and `message`.
  - `chunks_created` and `vectors_indexed` do **not** exist in `IngestionResponse`; they were only queried by the Phase 3 ad-hoc verification script (`ing.json().get(...)` returning `None`).
  - No schema/service bug existed in the backend; preserved the existing `IngestionResponse` contract.
- **Regression Test:** `test_document_ingest_endpoint_returns_populated_counts` verifies `POST /api/v1/documents/{id}/ingest` returns `status == "completed"`, `chunk_count >= 1`, `total_tokens >= 1`, and `pages_processed == 1`.

---

## 3. OCR Safety Hardening (`backend/ingestion/ocr.py`, `backend/ingestion/extractor.py`)

- **Root Cause:** When Tesseract was unavailable, `extract_text_with_ocr()` returned fabricated placeholder text (`"[Scanned Document Page N: K image layer(s) processed]"`) with a misleading `confidence = 0.88` and `requires_human_verification = False`.
- **Fix Applied:**
  - Removed the fabricated placeholder text and `0.88` confidence score when Tesseract is unavailable or fails.
  - Now returns `("", 0.0, True, [])` for image-only scanned pages without Tesseract (and `(raster_text, 0.0, True, [])` if an embedded text layer is present without OCR), logging a warning.
  - Updated `backend/ingestion/extractor.py` so `is_ocr = True` is still recorded on scanned pages even when `ocr_text` is empty (`requires_human_verification = True`, `ocr_confidence = 0.0`).
  - Preserved normal native text-based PDF extraction unchanged.
  - Updated `tests/unit/test_ocr_pipeline.py::test_mixed_pdf_extraction` to assert `ocr_confidence == 0.0` and `requires_human_verification is True` when `is_tesseract_available()` is `False`, and `ocr_confidence > 0.0` when Tesseract is installed.
- **Regression Test:** `test_scanned_pdf_without_tesseract_never_fabricates_text_or_confidence` mocks `get_tesseract_cmd -> None` and verifies scanned PDFs return `text == ""`, `ocr_confidence == 0.0`, `requires_human_verification is True`, and native text PDFs remain unaffected.

---

## 4. Files Modified & Added

- **Modified:**
  - `backend/rag/llm.py`
  - `backend/ingestion/ocr.py`
  - `backend/ingestion/extractor.py`
  - `tests/unit/test_ocr_pipeline.py`
- **Added:**
  - `tests/integration/test_phase3_1_reliability.py`

---

## 5. Verification Results

| Check | Command | Result |
| :--- | :--- | :--- |
| **Backend Ruff** | `.venv\Scripts\python.exe -m ruff check backend tests evaluation scripts` | `All checks passed!` |
| **Backend MyPy** | `.venv\Scripts\python.exe -m mypy backend evaluation scripts` | `Success: no issues found in 101 source files` |
| **Targeted OCR / RAG / Ingestion / Phase 3.1 Tests** | `.venv\Scripts\python.exe -m pytest tests/unit/test_ocr_pipeline.py tests/unit/test_rag_llm.py tests/integration/test_ingestion.py tests/integration/test_phase3_1_reliability.py -v` | `12 passed in 3.60s` |
| **Full Offline Pytest Suite** | `.venv\Scripts\python.exe -m pytest --tb=short` | `237 passed, 3 skipped in 25.67s` |
| **Live Infrastructure & Services (`RUN_LIVE_INFRA_TESTS=1`)** | `$env:RUN_LIVE_INFRA_TESTS="1"; .venv\Scripts\python.exe -m pytest tests/integration/test_phase2_live_infra.py tests/integration/test_phase3_live_services.py -v` | `9 passed in 53.47s` |

---

*Stopped after Phase 3.1. Awaiting user review before beginning Phase 4.*
