# Patient360 — Phase 0 Audit & Preservation Report

**Date:** 2026-12-16  
**Project Root:** `E:\project\Patient360`  
**Remote Repository:** `https://github.com/Yanshuptl18/Patient360.git`  
**Active Branch at Audit:** `fix-workspaces-test` (`8df54ce`)  
**Audit Mode:** Strictly read-only inspection (no source code modified, no files deleted, no Git history altered, no secrets exposed).

---

## Executive Summary

Patient360 is a full-stack clinical intelligence, grounded RAG, longitudinal timeline, bounded LangGraph agent, research matrix, and evaluation platform built with **FastAPI + SQLAlchemy 2 + Alembic + Qdrant + FastEmbed + LangGraph** on the backend and **React 18 + TypeScript + Vite + Tailwind CSS** on the frontend.

While automated unit/integration checks currently pass in **mock/SQLite mode** (218 Python tests passing, 22 Vitest frontend tests passing, `ruff check` passing, `tsc --noEmit` passing), **passing tests do not prove end-to-end production or real-service readiness**:
1. **Critical authentication/authorization vulnerabilities** exist in `backend/api/v1/auth.py` (`dev_otp` returned unconditionally in `/otp/request`, arbitrary role self-assignment including `admin` in `/otp/verify`, and unguarded public `/seed-demo-users`).
2. **Backend/Frontend integration drift**: `frontend/src/services/api.ts` (328 lines) is bypassed by almost every React component, which instead calls raw `fetch('/api/v1/...')`.
3. **Production configuration contradictions**: `deployment/docker-compose.prod.yml` fails `Settings.validate_production_safety()` on startup (missing `QDRANT_URL`, `QDRANT_API_KEY`, and HTTPS `CORS_ORIGINS`), and `.env.example` specifies `GEMINI_MODEL=gemini-3.5-flash-lite` while `config.py` / `render.yaml` use `gemini-2.5-flash-lite`.
4. **Local service & test gaps**: Qdrant (`localhost:6333`) and Tesseract OCR are not running/installed locally; PostgreSQL (`localhost:5432`) and Ollama (`localhost:11434`) are listening, but all 218 pytest tests run against SQLite + in-memory Qdrant + `MockLLMProvider`, and all Playwright E2E specs mock `**/api/v1/**` via `page.route`.
5. **Type-check gap**: `mypy backend` passes, but `mypy scripts` fails with 2 errors in `scripts/seed_demo_data.py`.

---

## Backup & Git Preservation Status

### Git State Observed
- **Working tree:** Clean (`nothing to commit, working tree clean`) on `fix-workspaces-test` (`8df54ce`), up to date with `origin/fix-workspaces-test`.
- **Local branches (11):**
  - `fix-workspaces-test` (`8df54ce`) — current
  - `main` (`f4e9a4f6`) — **diverges** from `origin/main` (`133d0af`)
  - `patient360-clean-architecture` (`4d33da6`)
  - `codex/patient360-single-production` (`839c323`)
  - `fix/patient360-production-deployment-cleanup` (`20ed23f`)
  - `phase-4-production-hardening` (`4ed36db`)
  - `phase-5-deployment-pilot-validation` (`dcd5df0`)
  - `phase-6-release-validation` (`5829eca`)
  - `phase-7-production-remediation` (`95ef946`)
  - `phase-8-controlled-staging-deployment` (`a052cab`)
  - `phase-9-staging-activation` (`6dfb2fa`)
- **Additional refs:** `refs/stash` (`e9a2267`), `refs/original/refs/heads/main` (`7928d50`), and a `refs/codex/turn-diffs/...` checkpoint ref.
- **Remote branches (5):** `origin/main`, `origin/fix-workspaces-test`, `origin/patient360-clean-architecture`, `origin/codex/patient360-single-production`, `origin/fix/patient360-production-deployment-cleanup`.

### Bundle Backup Verification & Creation
- **Pre-existing bundle:** None found in `E:\project`, `E:\`, Desktop, or Downloads.
- **Created & verified timestamped full bundle:**
  - Path: `E:\project\Patient360_backups\Patient360-full-20261216-105409.bundle`
  - Size: `780,842` bytes
  - Refs included: All `20` refs (`--all`, including all branches, `refs/stash`, `refs/original/refs/heads/main`, and `HEAD`)
  - Verification: `git bundle verify` returned `is okay` (`The bundle records a complete history`).

---

## 1. Existing Project Architecture

- **Backend (`backend/`):** FastAPI (`backend/main.py`) with `lifespan` hook (auto-creates tables via `Base.metadata.create_all` in non-production; skips in production), Prometheus `MetricsMiddleware`, `CORSMiddleware`, custom exception handlers, and `/api/v1` router (`backend/api/v1/__init__.py`).
  - **Core:** `config.py` (Pydantic `BaseSettings` with production safety validator), `database.py` (SQLAlchemy 2 engine with SQLite fallback in non-production), `security.py` (PyJWT + passlib/bcrypt), `secrets.py`, `logging.py`, `metrics.py`, `exceptions.py`.
  - **Domain Modules:** `auth`, `audit`, `patients`, `documents`, `ingestion`, `jobs`, `vector`, `retrieval`, `rag`, `timeline`, `agents`, `research`, `evaluation`.
  - **Persistence:** 11 SQLAlchemy models in `backend/models/` (`User`, `AuditLog`, `Patient`, `UserPatientPermission`, `Document`, `DocumentChunk`, `ClinicalEvent`, `ResearchStudy`, `EvaluationRun`, `AgentWorkflowRun`, `IngestionJob`), managed by 3 Alembic migrations in `alembic/versions/`.
  - **Vector & Retrieval:** `QdrantVectorStore` (`backend/vector/store.py`) + `FastEmbedProvider` (`BAAI/bge-small-en-v1.5`, 384 dims) + `BM25` + `RRF` + optional cross-encoder reranking.
  - **LLM Gateway (`backend/rag/llm.py`):** `MockLLMProvider`, Gemini HTTP adapter, Ollama HTTP adapter (`qwen3:4b`).
  - **Agentic Workflow (`backend/agents/`):** LangGraph state machine (`graph.py`, `state.py`, `tools.py`, `service.py`) with bounded iterations and Human-in-the-Loop review gate.
- **Frontend (`frontend/`):** React 18 + TypeScript + Vite (`5173` dev proxy for `/api` and `/health` -> `127.0.0.1:8000`) + Tailwind CSS. Feature-sliced under `frontend/src/features/` (`admin`, `agents`, `auth`, `documents`, `evaluation`, `patient`, `patients`, `rag`, `research`, `timeline`) plus shared `components/`.
- **Deployment & Tooling:** `deployment/docker-compose.yml`, `deployment/docker-compose.prod.yml`, `deployment/docker/{backend,frontend}.Dockerfile`, `deployment/nginx/nginx.conf{,.template}`, `render.yaml`, `frontend/vercel.json`, `.github/workflows/ci.yml`.
- **Scripts & Benchmarks:** `scripts/seed_demo_data.py`, `evaluation/runners/run_benchmark.py`.

---

## 2. Complete Feature Inventory

| Feature | Frontend Component(s) | Backend API (`/api/v1/...`) | Database Model(s) | Tests |
| :--- | :--- | :--- | :--- | :--- |
| **System Health & Metrics** | `HealthStatus.tsx` | `/health`, `/health/live`, `/health/ready`, `/health/release`, `/metrics` | — (probes DB, Qdrant, storage, LLM) | `test_health.py`, `test_metrics.py`, `test_production_config.py` |
| **Auth, RBAC, OTP & Demo Login** | `AuthContext.tsx`, `LoginModal.tsx`, `DemoRoleSelector.tsx` | `/auth/login`, `/auth/refresh`, `/auth/me`, `/auth/otp/request`, `/auth/otp/verify`, `/auth/demo-roles`, `/auth/demo-login`, `/auth/seed-demo-users`, `/auth/users`, `/auth/audit-logs` | `User`, `AuditLog` | `test_auth.py`, `test_security*.py`, `auth.test.ts`, `auth-workflows.spec.ts` (mocked) |
| **Patient Dossiers & Isolation** | `PatientList.tsx`, `CreatePatientModal.tsx`, `PatientPortal.tsx` | `/patients`, `/patients/{id}`, `/patients/{id}/permissions` | `Patient`, `UserPatientPermission` | `test_patients.py`, `patient-isolation.spec.ts` (mocked) |
| **Document Upload, Storage & Chunks** | `DocumentList.tsx`, `DocumentUploadModal.tsx`, `ChunkInspectorModal.tsx`, `PDFCitationViewerModal.tsx` | `/documents/upload`, `/documents`, `/documents/{id}`, `/documents/{id}/download`, `/documents/{id}/chunks` | `Document`, `DocumentChunk` | `test_documents.py`, `test_storage.py`, `document-ingestion.spec.ts` (mocked) |
| **Ingestion & Async Jobs** | `DocumentList.tsx` | `/documents/{id}/ingest`, `/recover`, `/ingest-async`, `/documents/jobs/{job_id}`, `/retry` | `Document`, `DocumentChunk`, `IngestionJob` | `test_ingestion.py`, `test_ingestion_recovery.py`, `test_async_jobs.py`, `test_ocr_pipeline.py` |
| **Vector & Hybrid Search** | `SemanticSearchModal.tsx` | `/vector/stats`, `/vector/search`, `/vector/hybrid-search` | `DocumentChunk` + Qdrant | `test_vector_indexing.py`, `test_hybrid_retrieval.py`, `test_bm25.py`, `test_rrf.py` |
| **Grounded RAG & Citations** | `ClinicalRAGPanel.tsx` | `/rag/query`, `/rag/feedback` | `AuditLog`, `DocumentChunk` | `test_rag_pipeline.py`, `test_rag_*.py`, `test_adversarial_citations.py`, `clinical-rag.spec.ts` (mocked) |
| **Clinical Timeline & Contradictions** | `ClinicalTimelinePanel.tsx` | `/timeline/patients/{patient_id}`, `/extract`, `/contradictions` | `ClinicalEvent` | `test_timeline_pipeline.py`, `test_clinical_extractor.py`, `test_contradiction_detector.py`, `timeline.test.tsx` |
| **Bounded Agentic Workflows & HITL** | `ClinicalAgentPanel.tsx` | `/agents/runs`, `/agents/runs/{run_id}`, `/agents/runs/{run_id}/review`, `/agents/patients/{patient_id}/runs` | `AgentWorkflowRun` | `test_agent_workflow.py`, `test_agent_*.py`, `agent.test.tsx` |
| **Research Intelligence Matrix** | `ResearchIntelligencePanel.tsx` | `/research/extract/{document_id}`, `/studies`, `/studies/{id}`, `/compare`, `/export` | `ResearchStudy` | `test_research_pipeline.py`, `test_research_matrix.py`, `test_study_extractor.py`, `research-workflow.spec.ts` (mocked) |
| **Evaluation Laboratory** | `EvaluationLabPanel.tsx` | `/evaluation/runs`, `/evaluation/runs/{run_id}`, `/evaluation/benchmark-dataset` | `EvaluationRun` | `test_evaluation_pipeline.py`, `test_evaluation_*.py` |
| **Admin Operational Dashboard** | `OperationalDashboard.tsx` | `/auth/audit-logs`, `/health`, `/vector/stats` | `AuditLog`, `Patient`, `Document` | `dashboard.test.tsx`, `workspaces.test.tsx` |

---

## 3. Verification Status (Observed vs. Unverified)

| Area | Status | Evidence & Caveats |
| :--- | :--- | :--- |
| **Backend Ruff Lint** | **Working** | `.venv\Scripts\python.exe -m ruff check backend tests evaluation scripts` -> `All checks passed!` |
| **Backend Mypy (`backend/`)** | **Working** | `mypy backend` passes (0 errors in `backend/`). |
| **Backend Mypy (`scripts/`)** | **Broken** | `mypy backend evaluation scripts` fails with 2 errors in `scripts/seed_demo_data.py` (lines 167, 645). |
| **Backend Pytest Suite** | **Passing in Mock/SQLite Only** | 218 tests pass in 30s, **but** `tests/conftest.py` forces `ENVIRONMENT=testing`, `DATABASE_URL=sqlite:///./test_patient360.db`, `LLM_PROVIDER=mock`, and in-memory Qdrant. |
| **Frontend Type-Check & Vitest** | **Working** | `tsc --noEmit` passes; 7 test files / 22 tests pass in `vitest run`. |
| **Frontend E2E (Playwright)** | **Unverified against live backend** | All 5 `.spec.ts` files mock `**/api/v1/**` via `page.route()`; live backend integration is not exercised. |
| **PostgreSQL Connectivity** | **Partially Verified** | `localhost:5432` is listening locally; Alembic migrations and live Postgres CRUD were **not** executed against `localhost:5432` in this audit. |
| **Qdrant Vector Service** | **Not Running Locally** | `localhost:6333` is closed (`TcpTestSucceeded: False`). Non-test code silently falls back to ephemeral in-memory Qdrant when `ENVIRONMENT != production`. |
| **OCR Pipeline (Tesseract)** | **Broken Locally** | `tesseract` binary is not installed on PATH; scanned PDF OCR will fail at runtime locally. |
| **Live LLM Providers (Gemini / Ollama)** | **Unverified** | `localhost:11434` (Ollama) is listening, but live RAG/timeline/agent calls with Ollama or Gemini were not tested; `.env.example` lists non-standard `GEMINI_MODEL=gemini-3.5-flash-lite`. |
| **Docker Production Compose** | **Broken** | `deployment/docker-compose.prod.yml` fails `Settings.validate_production_safety()` (missing `QDRANT_URL`, `QDRANT_API_KEY`, HTTPS `CORS_ORIGINS`). |

---

## 4. File Cleanup Recommendations

| Path | Classification | Recommendation |
| :--- | :--- | :--- |
| `frontend/src/components/AboutPlatform.tsx` | **Duplicate / Unused** | Remove after confirming `AboutPage.tsx` covers all content (currently unreferenced anywhere in `frontend/src/`). |
| `patient360_dev.db`, `test_patient360.db` | **Local Runtime Artifacts** | Untracked/ignored SQLite files in repo root (`385 KB` & `639 KB`). Clean/archive during local rebuild; keep ignored in `.gitignore`. |
| `storage/documents/00/`, `01/`, `02/`, etc. | **Test/Upload Artifacts** | Hash-sharded PDFs mixed with flat demo PDFs (`Arthur_Dent_*.pdf`, etc.). Separate demo seed assets from runtime `storage/documents/`. |
| `deployment/nginx/nginx.conf` vs `nginx.conf.template` | **Conflicting / Duplicate** | Consolidate to one parameterized template used by `frontend.Dockerfile`. |
| `deployment/gcp/` (open in editor, absent from workspace) | **Missing / Out-of-Sync** | Editor tabs reference `deployment/gcp/{deploy.ps1,deploy.sh,cloudbuild.yaml}`, which do not exist on disk in `E:\project\Patient360\deployment\`. Confirm whether GCP deployment is abandoned in favor of Render + Vercel. |
| Local branches `phase-4..9`, `codex/*`, `fix/*`, `refs/original/*` | **Stale Git Refs** | Keep preserved in the `.bundle` backup; after clean rebuild verification, prune obsolete local branches if desired. |

---

## 5. Backend & Frontend Issues

### Backend Issues
1. **In-process job executor (`backend/jobs/service.py`):** Uses `ThreadPoolExecutor(max_workers=4)` in memory; jobs in `queued`/`processing` are orphaned if the server restarts, and `lifespan` in `backend/main.py` does not auto-recover orphaned jobs on startup.
2. **JWT secret mismatch (`backend/core/security.py` vs `config.py`):** `config.py` validates `self.JWT_SECRET_KEY or self.SECRET_KEY`, whereas `security.py` signs/verifies exclusively with `settings.SECRET_KEY`.
3. **Silent dev fallbacks masking broken infra:** `database.py` silently falls back to `%TEMP%/patient360_runtime.db` (or `:memory:`), and `store.py` silently falls back to `QdrantClient(":memory:")` in non-production, hiding misconfigured Postgres/Qdrant during local development.
4. **Type errors in `scripts/seed_demo_data.py`:** `mypy` reports 2 errors (`Invalid index type "object" for "dict[str, Patient]"` and `Document`).
5. **Local `.env` drift:** Local `.env` (modified `11-10-2026`) is missing `DEMO_MODE` (present in `.env.example`), and `.env.example` has `GEMINI_MODEL=gemini-3.5-flash-lite` instead of `gemini-2.5-flash-lite`.

### Frontend Issues
1. **`frontend/src/services/api.ts` is bypassed:** All 16 feature/component files (`App.tsx`, `AuthContext.tsx`, `DocumentList.tsx`, `ClinicalRAGPanel.tsx`, etc.) use raw `fetch('/api/v1/...')` instead of `apiClient`. Consequently, `VITE_API_URL`, centralized `ApiError` handling, and `patient360:auth-expired` 401 event dispatching are dead code at runtime.
2. **Hardcoded Render backend URL in `frontend/vercel.json`:** Rewrites point to `https://patient360-backend.onrender.com/...`; if deploying a separate staging/preview or custom domain, this couples Vercel directly to one Render service.
3. **Large monolithic `App.tsx` (858 lines):** Mixes routing/view state, role-specific workspace layouts, and direct API calls.

---

## 6. Database & Migration Issues

1. **Dual schema initialization:** `backend/main.py` runs `Base.metadata.create_all(bind=engine)` on startup in non-production, while production (`render.yaml`) runs `alembic upgrade head`. Running `create_all()` locally can mask missing Alembic migrations.
2. **Empty-DB idempotency workaround in `d676e66d42c9_initial_schema.py`:** The initial migration checks `existing_tables` before creating tables, which can hide schema drift if tables were previously created by `create_all()` with slightly different column/index definitions.
3. **Unverified PostgreSQL migration parity:** Migrations were written/tested primarily against SQLite in CI; full `alembic upgrade head` -> `downgrade` -> `upgrade` against PostgreSQL 16 (and Neon) needs explicit local verification.

---

## 7. Testing Gaps

1. **No live-service integration tests:** All 218 pytest tests run with SQLite + `:memory:` Qdrant + `MockLLMProvider`. Real PostgreSQL, real Qdrant, FastEmbed model download/inference, Ollama, and Gemini paths are unverified in automated tests.
2. **No real E2E tests:** All 5 Playwright specs (`frontend/e2e/*.spec.ts`) stub backend responses via `page.route()`.
3. **CI scope gaps:** `.github/workflows/ci.yml` runs `mypy backend` (skipping `scripts/` and `evaluation/`), does not run Playwright E2E, and does not test `alembic upgrade head` against a real Postgres service container.
4. **OCR runtime dependency:** `test_ocr_pipeline.py` passes via mocks, while `tesseract` is missing locally.

---

## 8. Security Issues (Critical & High Priority)

1. **[CRITICAL] Unconditional OTP leakage (`backend/api/v1/auth.py` `/otp/request`):** Returns `dev_otp=code` in the HTTP response body in **all** environments (including production!), using non-cryptographic `random.randint`.
2. **[CRITICAL] Arbitrary privilege escalation via OTP self-registration (`backend/api/v1/auth.py` `/otp/verify`):** If the email does not exist, `/otp/verify` auto-creates a user with **whatever `role` the client supplies** (including `admin` or `hospital_admin`). Combined with #1, any unauthenticated attacker can mint an `admin` JWT in 2 requests.
3. **[CRITICAL] Unguarded `/auth/seed-demo-users` (`backend/api/v1/auth.py`):** Publicly accessible `POST` endpoint with no `DEMO_MODE` or `is_production` check; creates `admin@patient360.org` with hardcoded password `Patient360Secure!`.
4. **[HIGH] `JWT_SECRET_KEY` ignored at runtime (`backend/core/security.py`):** `config.py` validates `JWT_SECRET_KEY or SECRET_KEY`, but `security.py` only uses `settings.SECRET_KEY`.
5. **[HIGH] In-memory `OTP_REGISTRY`:** Stored in a process-local Python dict with no rate limiting or multi-worker/restart persistence.

---

## 9. Proposed Clean Project Structure

Keep the existing clean modular layout (`backend/`, `frontend/`, `alembic/`, `tests/`, `scripts/`, `evaluation/`, `deployment/`) while removing dead/duplicate files and enforcing strict boundaries:
- `backend/core/` — unify `JWT_SECRET_KEY` / `SECRET_KEY`, remove silent SQLite/in-memory Qdrant fallbacks unless an explicit `ALLOW_IN_MEMORY_FALLBACKS=true` dev flag is set.
- `backend/api/v1/auth.py` — gate `/demo-*`, `/seed-demo-users`, and `dev_otp` strictly behind `DEMO_MODE and not is_production`; restrict self-registration roles to non-privileged roles (or require admin invite); use `secrets` for OTP generation.
- `frontend/src/` — remove `AboutPlatform.tsx`, refactor all 16 components to use `services/api.ts` (`apiClient`), and split role workspaces out of `App.tsx` into `features/workspaces/`.
- `deployment/` — fix `docker-compose.prod.yml` to align with `validate_production_safety()`, consolidate `nginx.conf.template`, and align `.env.example` (`gemini-2.5-flash-lite`, `DEMO_MODE`).

---

## 10. Phased Local Rebuild & Verification Plan

| Phase | Scope | Key Actions & Exit Criteria |
| :--- | :--- | :--- |
| **Phase 1: Security & Auth Hardening** | `backend/api/v1/auth.py`, `backend/core/security.py`, `backend/core/config.py` | Fix OTP leakage (`dev_otp`), block privileged role self-registration, gate `/seed-demo-users` behind `DEMO_MODE and not is_production`, unify `JWT_SECRET_KEY`, add regression security tests. |
| **Phase 2: Local Infrastructure & DB Parity** | Docker Compose (`postgres` + `qdrant`), Alembic, `.env`, `scripts/seed_demo_data.py` | Start local Postgres & Qdrant, fix `scripts/seed_demo_data.py` mypy errors, run `alembic upgrade head` against local Postgres, seed demo data, verify without silent SQLite/memory fallbacks. |
| **Phase 3: Backend Service & LLM Verification** | Ingestion, OCR, Qdrant, RAG, Timeline, Agents, Research, Evaluation | Verify FastEmbed + Qdrant indexing/search, test Ollama (`qwen3:4b`) / Gemini (`gemini-2.5-flash-lite`) end-to-end, wire startup recovery for orphaned `IngestionJob`s, document Tesseract requirement. |
| **Phase 4: Frontend Consolidation & Cleanup** | `frontend/src/`, `services/api.ts`, `App.tsx`, `AboutPlatform.tsx` | Remove `AboutPlatform.tsx`, route all API calls through `services/api.ts`, split `App.tsx`, verify `tsc --noEmit`, `vitest`, and `vite build`. |
| **Phase 5: Full-Stack E2E & Deployment Alignment** | Playwright, `docker-compose.prod.yml`, `nginx.conf.template`, `ci.yml` | Run unmocked Playwright smoke tests against live local backend + Postgres + Qdrant, fix `docker-compose.prod.yml` & `.env.example`, align `main` with `origin/main` before pushing. |

---

*Awaiting user approval before proceeding to Phase 1.*
