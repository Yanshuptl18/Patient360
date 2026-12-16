# Patient360 — Release Change Inventory (Phases 0–6)

**Branch:** `fix-workspaces-test` (`8df54ce`)  
**Total Working Tree Changes:** 32 Modified, 1 Deleted, 20 Untracked (tests + phase/release reports)

---

## 1. Backend (`10` Modified)

| File | Status | Purpose |
| :--- | :--- | :--- |
| `backend/api/v1/auth.py` | Modified | `secrets` OTP PRNG, rate limiting, attempt lockout, `PUBLIC_REGISTRATION_ROLES`, demo guards, `503 OTP_UNAVAILABLE` in production. |
| `backend/auth/service.py` | Modified | Defense-in-depth `is_production` / `DEMO_MODE` guards on `seed_default_users` & `ensure_demo_user_and_permissions`. |
| `backend/core/config.py` | Modified | `EXPOSE_DEV_OTP`, `ALLOW_DEV_FALLBACKS`, `jwt_signing_secret`, production safety checks. |
| `backend/core/database.py` | Modified | Removed silent SQLite fallback when `ALLOW_DEV_FALLBACKS=False` in development. |
| `backend/core/security.py` | Modified | Unified JWT signing/verification on `settings.jwt_signing_secret`. |
| `backend/documents/service.py` | Modified | Added Qdrant vector cleanup (`delete_document_chunks`) inside `delete_document()`. |
| `backend/ingestion/extractor.py` | Modified | Preserved `is_ocr=True` on scanned pages even when Tesseract is unavailable. |
| `backend/ingestion/ocr.py` | Modified | Removed fabricated placeholder text & `0.88` confidence when Tesseract is unavailable (`("", 0.0, True, [])`). |
| `backend/rag/llm.py` | Modified | `MockLLMProvider` contraction & `<2`-char token filtering; `OllamaLLMProvider.check_health()` exact/quantized tag matching. |
| `backend/vector/store.py` | Modified | Removed silent in-memory Qdrant fallback when `ALLOW_DEV_FALLBACKS=False` in development. |
| `scripts/seed_demo_data.py` | Modified | Fixed 2 `mypy` dict-key type errors. |

---

## 2. Frontend (`19` Modified, `1` Deleted)

| File | Status | Purpose |
| :--- | :--- | :--- |
| `frontend/src/components/AboutPlatform.tsx` | **Deleted** | Unreferenced stale dark-theme duplicate superseded by `AboutPage.tsx`. |
| `frontend/src/services/api.ts` | Modified | Centralized typed `apiRequest`/`apiBlob` client; fixed drifted `/research/*`, `/evaluation/*`, and `/documents/upload` paths. |
| `frontend/src/features/auth/AuthContext.tsx` | Modified | Routed through `services/api.ts`; wired `patient360:auth-expired` 401 listener. |
| `frontend/src/features/auth/LoginModal.tsx` | Modified | Removed stale `admin` option from public registration; fixed modal viewport clipping (`max-h-[90vh] overflow-y-auto`). |
| `frontend/src/features/documents/DocumentUploadModal.tsx` | Modified | Fixed broken `POST /api/v1/documents` -> `api.documents.upload()` (`POST /api/v1/documents/upload`). |
| `frontend/src/App.tsx`, `HealthStatus.tsx`, `OperationalDashboard.tsx`, `ClinicalAgentPanel.tsx`, `ChunkInspectorModal.tsx`, `DocumentList.tsx`, `PDFCitationViewerModal.tsx`, `SemanticSearchModal.tsx`, `EvaluationLabPanel.tsx`, `CreatePatientModal.tsx`, `PatientList.tsx`, `ClinicalRAGPanel.tsx`, `ResearchIntelligencePanel.tsx`, `ClinicalTimelinePanel.tsx` | Modified | Consolidated all raw `fetch()` calls through `services/api.ts`. |

---

## 3. Tests (`1` Modified, `7` Added)

| File | Status | Category |
| :--- | :--- | :--- |
| `tests/unit/test_ocr_pipeline.py` | Modified | Updated `test_mixed_pdf_extraction` for safe no-Tesseract OCR behavior. |
| `tests/integration/test_phase1_security.py` | Added | OTP suppression/rate-limit/expiry/reuse, RBAC registration, demo guards, JWT secret consistency. |
| `tests/integration/test_phase2_live_infra.py` | Added | Fallback enforcement (offline) + live Postgres/Qdrant CRUD & FastEmbed (`RUN_LIVE_INFRA_TESTS=1`). |
| `tests/integration/test_phase3_live_services.py` | Added | Ollama health-tag precision/timeout (offline) + live Ollama (`RUN_LIVE_INFRA_TESTS=1`). |
| `tests/integration/test_phase3_1_reliability.py` | Added | MockLLM contraction abstention, `/ingest` counts, OCR-unavailable safety. |
| `tests/integration/test_phase5_1_remediation.py` | Added | Production OTP `503` + password login, storage restart persistence + Qdrant vector cleanup, config alignment. |
| `frontend/src/__tests__/otp_unavailable.test.tsx` | Added | Vitest test for `LoginModal` `503 OTP_UNAVAILABLE` error display. |
| `frontend/e2e/live-backend.spec.ts` | Added | Unmocked Playwright E2E suite against live local backend, Postgres, and Qdrant. |

---

## 4. Infrastructure (`2` Modified)

| File | Status | Purpose |
| :--- | :--- | :--- |
| `.env.example` | Modified | Updated `GEMINI_MODEL=gemini-2.5-flash-lite`; added `EXPOSE_DEV_OTP=false`, `ALLOW_DEV_FALLBACKS=false`. |
| `deployment/docker-compose.prod.yml` | Modified | Removed obsolete `version`; aligned `QDRANT_URL`, `QDRANT_API_KEY`, `CORS_ORIGINS`, and persistent `/var/data/patient360_documents` volume with `Settings`. |

---

## 5. Documentation (`11` Added)

- `PHASE_0_AUDIT_REPORT.md`, `PHASE_1_SECURITY_REPORT.md`, `PHASE_2_INFRASTRUCTURE_REPORT.md`, `PHASE_3_BACKEND_RAG_AGENT_REPORT.md`, `PHASE_3_1_RELIABILITY_REPORT.md`, `PHASE_4_FRONTEND_REPORT.md`, `PHASE_5_PRODUCTION_READINESS_REPORT.md`, `PHASE_5_1_REMEDIATION_REPORT.md`, `PHASE_6_GIT_RELEASE_AUDIT_REPORT.md`, `PRODUCTION_ENVIRONMENT_VARIABLES.md`, `PRODUCTION_DEPLOYMENT_CHECKLIST.md`, `RELEASE_CHANGE_INVENTORY.md`, `GIT_INTEGRATION_PLAN.md`.
