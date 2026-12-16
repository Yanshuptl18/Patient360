# Patient360 — Phase 5.1 Production Blocker Remediation Report

**Date:** 2026-12-16  
**Project Root:** `E:\project\Patient360`  
**Branch:** `fix-workspaces-test` (no commits, no pushes, no deploys, no hosting changes)

---

## 1. Persistent Document Storage & Vector Cleanup

- **Storage Abstraction (`backend/documents/storage.py`):** Preserved `DocumentStorageBackend` protocol and `DocumentStorage` disk adapter unchanged for local development.
- **Bug Fixed (`backend/documents/service.py`):** `delete_document()` previously soft-deleted the SQL row and unlinked the physical file without purging Qdrant vectors. Added `get_vector_store().delete_document_chunks(doc.id)` so deleted documents are removed from storage, PostgreSQL, and Qdrant.
- **Hosting Persistence Limitation Documented:**
  - `render.yaml` free-tier uses `STORAGE_MODE=ephemeral` (`/tmp/patient360_documents`). Raw uploaded PDFs do **not** survive Render free-tier container restarts (while extracted chunks and vectors persist in Neon + Qdrant).
  - Persistent original PDF storage in production requires either a paid **Render Persistent Disk** (`STORAGE_MODE=persistent`, `STORAGE_LOCAL_PATH=/var/data/patient360_documents`) or Docker Compose (`deployment/docker-compose.prod.yml`, now configured with `STORAGE_MODE=persistent` and `document_prod_storage:/var/data/patient360_documents`).
- **Evidence:** `test_document_persistence_across_simulated_restarts_and_vector_cleanup` (`tests/integration/test_phase5_1_remediation.py`) passed.

---

## 2. Production OTP Strategy (`backend/api/v1/auth.py`, `LoginModal.tsx`)

- **Backend Fix (`backend/api/v1/auth.py`):**
  - Added `_ensure_otp_available()` called at the start of both `POST /api/v1/auth/otp/request` and `POST /api/v1/auth/otp/verify`.
  - When `settings.is_production` is `True` (and no email provider is configured), both endpoints return `503 Service Unavailable` with `error.code = "OTP_UNAVAILABLE"` and a clear message directing users to password login.
  - Development/testing OTP behavior, password login (`/api/v1/auth/login`), and public registration role restrictions (`PUBLIC_REGISTRATION_ROLES`) are preserved.
- **Frontend Verification (`frontend/src/features/auth/LoginModal.tsx`):**
  - `LoginModal` + `apiRequest` displays the backend `503 OTP_UNAVAILABLE` message cleanly in the error banner rather than failing silently.
- **Evidence:**
  - `test_production_disables_otp_while_preserving_password_login` (`tests/integration/test_phase5_1_remediation.py`) passed.
  - `test_otp_never_exposes_code_in_production` (`tests/integration/test_phase1_security.py`) passed.
  - `otp_unavailable.test.tsx` (`frontend/src/__tests__/otp_unavailable.test.tsx`) passed.

---

## 3. Configuration Cleanup (`.env.example`, `deployment/docker-compose.prod.yml`)

- **`.env.example`:**
  - Fixed `GEMINI_MODEL=gemini-3.5-flash-lite` -> `GEMINI_MODEL=gemini-2.5-flash-lite`.
  - Added `EXPOSE_DEV_OTP=false` and `ALLOW_DEV_FALLBACKS=false`.
- **`deployment/docker-compose.prod.yml`:**
  - Removed obsolete `version: "3.8"` attribute.
  - Added `QDRANT_URL`, `QDRANT_API_KEY`, `CORS_ORIGINS`, `CORS_ORIGIN_REGEX`, and `STORAGE_MODE: persistent` (`STORAGE_LOCAL_PATH: /var/data/patient360_documents`) so the compose spec aligns with `Settings.validate_production_safety()`.
- **Evidence:** `docker compose -f deployment/docker-compose.prod.yml config --quiet` exited `0`; `test_env_example_and_production_compose_settings_alignment` passed.

---

## 4. OCR Production Compatibility

- **Render Native Python Runtime (`render.yaml`, `runtime: python`):** Cannot install OS-level `tesseract-ocr` via `apt-get`; therefore **OCR is NOT production-ready on the Render native Python runtime**.
- **Docker Alternative (`deployment/docker/backend.Dockerfile`):** Installs `tesseract-ocr` and `tesseract-ocr-eng` in the `runner` stage and supports real OCR on scanned PDFs.
- **Safety Preserved:** When Tesseract is absent, `backend/ingestion/ocr.py` returns `("", 0.0, True, [])` (`requires_human_verification=True`, no placeholder text or fabricated confidence).

---

## 5. Verification Results (Mocked vs. Real Services)

| Suite | Mode | Result |
| :--- | :--- | :--- |
| **Backend Ruff** | Static lint | `All checks passed!` |
| **Backend MyPy** | Static type check (`101` files) | `Success: no issues found in 101 source files` |
| **Backend Offline Pytest** | Mocked/SQLite (`test_patient360.db`, `:memory:` Qdrant, Mock LLM) | `240 passed, 3 skipped (24.81s)` |
| **Live Postgres & Qdrant Tests** | Real Docker Postgres (`5433`) + Real Docker Qdrant (`6333`) + FastEmbed (`RUN_LIVE_INFRA_TESTS=1`) | `5 passed (34.71s)` |
| **Frontend Type-Check, Vitest & Build** | `tsc --noEmit`, `vitest run` (jsdom), `vite build` | `0` TS errors; `8` files / `23` tests passed (`9.85s`); Vite built in `9.36s` |
| **Live-Backend Playwright E2E** | Real `uvicorn` (`127.0.0.1:8000`, `LLM_PROVIDER=mock`) + Postgres (`5433`) + Qdrant (`6333`) | `2 passed (19.8s)` |
| **Docker Compose Prod Config** | `docker compose -f deployment/docker-compose.prod.yml config --quiet` | Exit `0` |

---

## 6. Files Modified & Added

- **Modified:** `backend/documents/service.py`, `backend/api/v1/auth.py`, `.env.example`, `deployment/docker-compose.prod.yml`, `tests/integration/test_phase1_security.py`, `PRODUCTION_ENVIRONMENT_VARIABLES.md`, `PRODUCTION_DEPLOYMENT_CHECKLIST.md`
- **Added:** `tests/integration/test_phase5_1_remediation.py`, `frontend/src/__tests__/otp_unavailable.test.tsx`, `PHASE_5_1_REMEDIATION_REPORT.md`

---

*Stopped after Phase 5.1. Awaiting user review before any commits, pushes, or deployments.*
