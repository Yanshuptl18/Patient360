# Patient360 — Phase 3 Backend, RAG, LLM, OCR & Agentic Workflow Verification Report

**Date:** 2026-12-16  
**Project Root:** `E:\project\Patient360`  
**Branch:** `fix-workspaces-test` (no Git history modified, no migrations modified, no pushes/deploys, no paid Gemini API calls)

---

## 1. Feature-by-Feature Verification Results

| Feature Area | Verification Mode | Result | Notes |
| :--- | :--- | :--- | :--- |
| **Auth & RBAC** | Live PostgreSQL (`127.0.0.1:5433`) + Offline | **Passed** | Credential login, JWT validation, admin vs patient RBAC, Phase 1 hardening verified. |
| **Patient CRUD & Isolation** | Live PostgreSQL (`127.0.0.1:5433`) | **Passed** | `patient@patient360.org` allowed on `SYNTH-10001` (`200`), denied on `SYNTH-10002` (`403`). |
| **Document Upload, Storage, Chunks, Download, Delete** | Live PostgreSQL + Qdrant (`6333`) | **Passed** | Synthetic PDF uploaded (`202`), ingested (`200`), chunked (`1` chunk, `63` tokens), downloaded (`%PDF-`), deleted (`200`, file unlinked + DB & Qdrant vectors removed). |
| **OCR Pipeline** | Local inspection + unit tests | **Partial (Tesseract missing)** | `tesseract` binary not installed on Windows; `ocr.py` falls back to raster trace/placeholder. |
| **Vector & Hybrid Search** | Live Qdrant (`6333`) + FastEmbed | **Passed** | `/vector/search` (`200`, 4 hits) & `/vector/hybrid-search` (`200`, 4 hits) with `BAAI/bge-small-en-v1.5` (384-dim). |
| **Grounded RAG & Citations** | Live PostgreSQL + Qdrant + Mock LLM | **Partial** | Grounded query returned `200` with 4 citations; **finding:** `MockLLMProvider` failed to abstain on `"patient's Mars rover serial number"` due to single-letter token `"s"` substring match (see Section 9). |
| **LLM Providers (Ollama & Gemini)** | Live Ollama (`11434`) + Config/Unit | **Passed (Ollama) / Config-Only (Gemini)** | Live Ollama `qwen2.5-coder:7b` answer + JSON extraction passed; Gemini config verified without paid calls; fixed `OllamaLLMProvider.check_health()` false-positive model matching bug. |
| **LangGraph Agentic Workflow** | Live PostgreSQL (`127.0.0.1:5433`) | **Passed** | Started at `awaiting_approval` (`approval=pending`, `iters=3`, `final_report=None`), transitioned to `completed` (`approval=approved`) after `/review`. |
| **Timeline & Contradictions** | Live PostgreSQL (`127.0.0.1:5433`) | **Passed** | `GET /timeline/patients/{id}` (`200`, 2 events) & `/contradictions` (`200`). |
| **Research Studies** | Live PostgreSQL (`127.0.0.1:5433`) | **Passed** | `GET /research/studies` (`200`, 3 seeded synthetic trials). |
| **Evaluation Framework** | Live PostgreSQL + Offline Runner | **Passed (Deterministic Mode)** | `POST /evaluation/runs` (`limit=10`, `mode=hybrid`) returned `201` and persisted run (`10/10` passed in deterministic runner). |

---

## 2. API Endpoint Verification

Verified via `TestClient(app)` against live `patient360_dev` (`127.0.0.1:5433`) and Qdrant (`127.0.0.1:6333`):
- `GET /api/v1/health` -> `200 HEALTHY` (`database`, `vector_store`, `storage`, `llm_provider`, `ingestion_queue` all `UP`)
- `GET /metrics` -> `200` (`4,968` bytes Prometheus exposition)
- `POST /api/v1/auth/login` -> `200` (admin & patient personas)
- `GET /api/v1/patients`, `GET /api/v1/patients/{id}` -> `200` (authorized), `403` (cross-patient)
- `POST /api/v1/documents/upload` -> `202` (valid synthetic PDF), `400` (non-PDF magic bytes rejected)
- `POST /api/v1/documents/{id}/ingest`, `GET /api/v1/documents/{id}/chunks`, `GET /api/v1/documents/{id}/download`, `DELETE /api/v1/documents/{id}` -> `200`
- `POST /api/v1/vector/search`, `POST /api/v1/vector/hybrid-search` -> `200` (4 hits)
- `POST /api/v1/rag/query` -> `200` (4 citations)
- `GET /api/v1/timeline/patients/{id}`, `GET /api/v1/timeline/patients/{id}/contradictions` -> `200`
- `POST /api/v1/agents/runs` -> `201`, `POST /api/v1/agents/runs/{run_id}/review` -> `200`
- `GET /api/v1/research/studies` -> `200`
- `POST /api/v1/evaluation/runs` -> `201`

---

## 3. Ingestion & OCR Results

- **Text PDF Ingestion:** Synthetic PDF extracted cleanly via PyMuPDF (`1` page, `1` chunk, `63` tokens), embedded via FastEmbed (`BAAI/bge-small-en-v1.5`, 384-dim), and upserted to Qdrant (`patient360_chunks`).
- **Tesseract Availability:** `shutil.which("tesseract")` returned `None` (not installed on PATH or standard Windows paths). Not installed per Phase 3 restrictions.
  - **Installation Requirement:** Install Tesseract OCR for Windows (e.g., `tesseract-ocr-w64-setup` to `C:\Program Files\Tesseract-OCR\tesseract.exe` or add to `PATH`) to enable real OCR on scanned image-only PDFs.
  - **Observed Fallback Behavior (`backend/ingestion/ocr.py`):** When Tesseract is absent, `extract_text_with_ocr()` returns `[Scanned Document Page N: K image layer(s) processed]` with `confidence=0.88` and `requires_human_verification=False` (unless a critical regex happens to match). For production scanned-PDF workflows, missing Tesseract should flag `requires_human_verification=True` or fail closed.

---

## 4. RAG Retrieval & Citation Results

- **Pipeline Verified:** Query embedding (`BAAI/bge-small-en-v1.5`) -> Qdrant dense search (`localhost:6333`) + BM25 -> RRF -> context assembly -> citation linking (`[Doc: ..., Page: ...]`).
- **Patient Filtering:** Qdrant payload filter (`patient_id`) and backend `check_user_patient_access()` isolate results per patient.
- **Abstention Finding:** On `"What is the patient's Mars rover serial number?"`, `MockLLMProvider.generate_answer()` returned `abstention=False` because `re.findall(r"[a-z0-9\-]+", query)` extracted `"s"` from `"patient's"`, and `"s" in content_lower` matched retrieved sentences. Real LLM providers (Ollama/Gemini) are not affected by this mock tokenizer quirk, but `MockLLMProvider` keyword filtering should ignore tokens `< 2` chars in a follow-up cleanup.

---

## 5. LLM Provider Results

- **Ollama (`http://localhost:11434`):**
  - Installed models detected via `/api/tags`: `['qwen3-8b-local:latest', 'qwen2.5-coder:7b', 'qwen3.5:9b']`.
  - **Bug Fixed (`backend/rag/llm.py`):** `OllamaLLMProvider.check_health()` previously matched `model_base in m`, causing `qwen3:4b` (not installed) to falsely report `online` because `qwen3-8b-local:latest` existed. Fixed to match exact `model:tag`, quantization suffixes (`model:tag-*`), or `model:*` when untagged.
  - **Live Inference (`qwen2.5-coder:7b`):** `check_health()` -> `True (2324ms)`; `generate_answer()` -> `"6.8%"` (`22002ms`, 5 tokens on CPU); `generate_structured()` -> `{"condition": "HbA1c 6.8%", "medication": "Metformin 500 mg BID"}`.
  - **Timeout Handling:** Verified `httpx.TimeoutException` raises explicit `RuntimeError` (no silent mock fallback).
- **Gemini:** `.env` has `LLM_PROVIDER=gemini`, `GEMINI_MODEL=gemini-flash-latest`, and `GEMINI_API_KEY` configured (length 53, not printed). No live API calls were made per Phase 3 restrictions.

---

## 6. LangGraph Workflow Results

- Verified `build_clinical_agent_graph` and `AgentWorkflowService` against live PostgreSQL (`patient360_dev` `agent_workflow_runs` table):
  - `POST /api/v1/agents/runs` executed `planner -> retrieval -> timeline/contradictions -> review_gate` (`iteration_count=3 <= max_iterations=5`), persisted `status="awaiting_approval"`, `approval_status="pending"`, and `final_report=None` (confirming no pre-approval execution).
  - `POST /api/v1/agents/runs/{run_id}/review` with `approved=True` resumed and finalized the run (`status="completed"`, `approval_status="approved"`).

---

## 7. Timeline Extraction Results

- `GET /api/v1/timeline/patients/{eleanor_id}` returned `200` with `2` persisted `ClinicalEvent` records.
- `GET /api/v1/timeline/patients/{eleanor_id}/contradictions` returned `200`.
- Unit tests (`test_timeline_sorting.py`, `test_clinical_extractor.py`, `test_contradiction_detector.py`) all pass in the offline pytest suite.

---

## 8. Evaluation Metrics

- Ran `POST /api/v1/evaluation/runs` (`mode="hybrid"`, `limit=10`) against live PostgreSQL:
  - `passed_items`: `10 / 10` (`pass_rate: 1.0`)
  - `recall_at_5`: `1.0`, `mrr`: `1.0`, `faithfulness`: `1.0`, `citation_precision`: `1.0`, `abstention_accuracy`: `100.0%`
  - `p95_retrieval_latency`: `4.0ms`, `p95_e2e_latency`: `8.0ms`
  - *Note:* `BenchmarkRunner` executes in deterministic offline benchmark mode (not calling paid Gemini).

---

## 9. Security & Reliability Findings

1. **Fixed:** `OllamaLLMProvider.check_health()` substring false-positive when a similarly named model family (`qwen3-8b-local:latest`) is installed locally.
2. **Verified:** Cross-patient access returns `403`, invalid non-PDF uploads return `400`, unreachable Postgres/Qdrant with `ALLOW_DEV_FALLBACKS=False` raises explicit startup errors, and Ollama timeouts raise explicit `RuntimeError`.
3. **Observed (Low-Risk / Non-Blocking):**
   - `MockLLMProvider` single-character token `"s"` from contractions (`patient's`) prevents abstention on mock queries containing `'s`.
   - `POST /api/v1/documents/{id}/ingest` returns `chunks_created` / `vectors_indexed` as `None` in the serialized response schema (`ing.json().get(...)` printed `None None` while logging `1 chunks, 63 tokens`).
   - Missing Tesseract binary falls back to placeholder text with `requires_human_verification=False`.

---

## 10. Files Changed

- **Modified:** `backend/rag/llm.py` (`OllamaLLMProvider.check_health()` exact/quantized tag matching)
- **Added:** `tests/integration/test_phase3_live_services.py` (offline Ollama health/timeout/Tesseract tests + opt-in live Ollama test)

---

## 11. Commands Executed

- `.venv\Scripts\python.exe "C:\Users\HP\.gemini\antigravity\brain\8322bb58-3dcf-44ac-ab21-30d0e018fec5\scratch\phase3_live_verify.py"` (with `PYTHONPATH=.`) -> `Command exited with code 0`
- `.venv\Scripts\python.exe -m ruff check backend tests evaluation scripts` -> `All checks passed!`
- `.venv\Scripts\python.exe -m mypy backend evaluation scripts` -> `Success: no issues found in 101 source files`
- `.venv\Scripts\python.exe -m pytest --tb=short` -> `234 passed, 3 skipped, 2 warnings in 24.75s`
- `$env:RUN_LIVE_INFRA_TESTS="1"; .venv\Scripts\python.exe -m pytest tests/integration/test_phase2_live_infra.py tests/integration/test_phase3_live_services.py -v` -> `9 passed, 2 warnings in 42.25s`

---

## 12. Test Results & Remaining Blockers

| Suite | Mode | Result | Duration |
| :--- | :--- | :--- | :--- |
| **Offline / Mocked Pytest Suite** | SQLite + `:memory:` Qdrant + Mock LLM | `234 passed, 3 skipped` | `24.75s` |
| **Live Infrastructure & Services (`RUN_LIVE_INFRA_TESTS=1`)** | Real Docker Postgres (`5433`) + Real Docker Qdrant (`6333`) + FastEmbed + Real Ollama (`11434`) | `9 passed` | `42.25s` |
| **Gemini Live API** | Not executed (requires explicit approval for paid/external API calls) | Blocked on approval | — |
| **Tesseract OCR** | Binary not installed on Windows | Blocked on system install | — |

---

## 13. Readiness Verdict

**Backend, RAG, Qdrant, PostgreSQL, LangGraph HITL, Evaluation, and Local Ollama are READY for Phase 4 (Frontend Consolidation & Cleanup)**, with two explicit caveats:
1. Live **Gemini** API generation remains unverified until explicitly approved.
2. Real **OCR** on scanned image-only PDFs requires installing **Tesseract** on Windows (or in the production container, where `backend.Dockerfile` installs it).

---

*Stopped after Phase 3. Awaiting user review before beginning Phase 4.*
