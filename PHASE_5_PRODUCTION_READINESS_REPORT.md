# Patient360 — Phase 5 Production Readiness Audit & Deployment Alignment Report

**Date:** 2026-12-16  
**Project Root:** `E:\project\Patient360`  
**Repository:** `https://github.com/Yanshuptl18/Patient360.git`  
**Active Local Branch:** `fix-workspaces-test` (all local changes preserved; no push/merge/deploy performed)

---

## Verdict: **Conditionally Ready for Production Deployment**

Patient360's core application stack (FastAPI backend, RBAC & Phase 1 auth hardening, Alembic schema on PostgreSQL 16, Qdrant 384-dim cosine vector store, FastEmbed `BAAI/bge-small-en-v1.5`, LangGraph HITL workflow, consolidated React/Vite frontend, `render.yaml`, and `frontend/vercel.json`) is verified locally and passes `Settings.validate_production_safety()` under simulated `render.yaml` production settings.

**Remaining Blockers Before Live Production Cutover:**
1. **[Blocker] Git Branch & Commit Alignment:** Local changes from Phases 1–5 are uncommitted on `fix-workspaces-test`, and local `main` (`f4e9a4f`) diverges from `origin/main` (`133d0af`). Must be committed, reviewed, and merged to `main` before Render/Vercel deploy.
2. **[Blocker] External Services Unverified (Pending Approval):** Live **Neon PostgreSQL**, live **Qdrant Cloud**, and live **Gemini API** (`gemini-2.5-flash-lite`) have not been probed in this audit per strict no-remote/no-paid-call rules.
3. **[Blocker] Production OTP Email Delivery:** `dev_otp` is suppressed in production (`None`), and no SMTP/transactional email adapter is configured in `backend/api/v1/auth.py` — OTP login cannot deliver codes in production until an email provider is wired (users must use `/auth/login` or OTP must be disabled/gated).
4. **[Moderate] `docker-compose.prod.yml` & `.env.example` Drift:** `deployment/docker-compose.prod.yml` fails `Settings.validate_production_safety()` as-is (missing `QDRANT_URL`, `QDRANT_API_KEY`, HTTPS `CORS_ORIGINS`), and `.env.example` lists `GEMINI_MODEL=gemini-3.5-flash-lite` instead of `gemini-2.5-flash-lite`.
5. **[Moderate] Single-Worker & Ephemeral Storage Constraints:** `OTP_REGISTRY` / `OTP_RATE_LIMITS` are process-local dicts (requires `--workers 1`, matching `render.yaml`), and `STORAGE_MODE=ephemeral` (`/tmp/patient360_documents`) means raw PDF downloads return `404` after Render container restarts (chunks/vectors persist in Neon + Qdrant).

---

## 1. Production Architecture Diagram

```mermaid
flowchart LR
    U["Browser / Clinician / Admin"] -->|HTTPS| V["Vercel SPA (frontend/vercel.json)"]
    V -->|/api/*, /health/* rewrite| R["Render Web Service (render.yaml, Uvicorn --workers 1)"]
    R -->|SQLAlchemy + psycopg2 + SSL| N["Neon Managed PostgreSQL"]
    R -->|HTTPS + API Key| Q["Qdrant Cloud (384-dim Cosine, patient360_chunks)"]
    R -->|HTTPS x-goog-api-key| G["Gemini API (gemini-2.5-flash-lite)"]
    R -->|Ephemeral /tmp/patient360_documents| S["Render Ephemeral Disk"]
```

---

## 2. Production Security Findings

| Severity | Finding | Affected File(s) | Evidence | Recommended Fix |
| :--- | :--- | :--- | :--- | :--- |
| **PASS** | JWT unified secret & prod strength check | `backend/core/config.py`, `backend/core/security.py` | `jwt_signing_secret` uses `JWT_SECRET_KEY or SECRET_KEY`; rejects `<32` chars and dev markers in prod. | Keep `SECRET_KEY` / `JWT_SECRET_KEY` >= 32 random bytes in Render. |
| **PASS** | OTP `dev_otp` suppressed in prod; `secrets` PRNG | `backend/api/v1/auth.py` | `_should_expose_dev_otp()` returns `False` when `is_production`; `EXPOSE_DEV_OTP=True` rejected in prod. | Verified by `test_otp_never_exposes_code_in_production`. |
| **PASS** | Public registration blocks privileged roles | `backend/api/v1/auth.py`, `LoginModal.tsx` | `PUBLIC_REGISTRATION_ROLES = {reviewer, researcher, patient}`; UI & API reject `admin`/`hospital_admin`. | Verified by `test_public_otp_registration_blocks_privileged_roles` & E2E. |
| **PASS** | Demo login & seeding disabled in prod | `backend/api/v1/auth.py`, `backend/auth/service.py` | `/seed-demo-users`, `/demo-login`, `/demo-roles` gated by `not is_production and DEMO_MODE`. | Keep `DEMO_MODE=false` in Render. |
| **PASS** | Strict HTTPS CORS validation | `backend/core/config.py` | Rejects HTTP, `*`, loopback, and unanchored `CORS_ORIGIN_REGEX` in prod. | Set `CORS_ORIGINS` to exact Vercel HTTPS URL(s). |
| **PASS** | PHI/secret log sanitization | `backend/core/logging.py`, `backend/audit/sanitizer.py` | Scrubs DB passwords, Gemini/Google keys, Bearer tokens, SSNs. | Verified by `test_security_hardening.py` & `test_phase2_clean_config.py`. |
| **HIGH** | No email provider for production OTP | `backend/api/v1/auth.py` | `request_otp()` stores OTP in memory and returns `dev_otp=None`, without sending an email. | Integrate SMTP/Resend/SES or disable `/otp/*` in production until wired. |
| **MEDIUM** | Process-local `OTP_REGISTRY` & rate limits | `backend/api/v1/auth.py` | Dicts reset on restart and are not shared across multiple workers. | Keep `--workers 1` on Render or move OTP/rate-limit state to Redis/Postgres. |
| **MEDIUM** | `slowapi` unused on `/auth/login` & `/rag/query` | `requirements.txt`, `backend/api/v1/` | `slowapi` is installed but not wired to `/auth/login` or `/rag/query`. | Add `slowapi` rate-limit decorators before scaling traffic. |
| **LOW** | Stateless JWTs lack logout revocation blocklist | `backend/core/security.py`, `backend/api/v1/auth.py` | `logout` clears client `localStorage` only; access tokens remain valid up to 30m. | Acceptable for pilot (`ACCESS_TOKEN_EXPIRE_MINUTES=30`); add `jti` blocklist for strict compliance. |

---

## 3. Database & Qdrant Production Audit

- **PostgreSQL / Neon:**
  - `ENVIRONMENT=production` requires `postgres://` / `postgresql://` `DATABASE_URL` and raises `RuntimeError` if unreachable (no SQLite fallback; `ALLOW_DEV_FALLBACKS=True` rejected in prod).
  - `backend/core/database.py` uses `pool_pre_ping=True`, `pool_size=5`, `max_overflow=10`, `pool_recycle=300`, `pool_timeout=10` (appropriate for Neon pooled endpoints with `?sslmode=require`).
  - Alembic chain (`d676e66d42c9 -> c9d29162d685 -> 81482697eea8`) verified on empty PostgreSQL 16 with `compare_metadata() == []` and clean `upgrade -> downgrade base -> upgrade head`.
  - No automatic demo seeding in `backend/main.py` lifespan; `create_all()` skipped in production.
- **Qdrant:**
  - `ENVIRONMENT=production` requires `QDRANT_URL` and `QDRANT_API_KEY`; refuses in-memory fallback (`503 VECTOR_STORE_UNAVAILABLE`).
  - Collection `patient360_chunks` uses `384` dims, `Cosine` distance, HNSW `m=16, ef_construct=100`, and `KEYWORD` payload indexes on `patient_id` and `document_id`.
  - Document deletion calls `delete_document_chunks()`, and re-ingestion deletes existing chunks before upsert.

---

## 4. LLM, Embedding & OCR Audit

- **Gemini:** `render.yaml` configures `LLM_PROVIDER=gemini`, `GEMINI_MODEL=gemini-2.5-flash-lite`, `ALLOW_MOCK_IN_PRODUCTION=false`, `LLM_FALLBACK_TO_MOCK=false`. Sends key via `x-goog-api-key` header (never URL query param). *Live Gemini API call not executed (awaiting approval).*
- **Ollama:** Not required in Render production (`LLM_PROVIDER=gemini`).
- **Embeddings & Reranking:** `FastEmbedProvider` (`BAAI/bge-small-en-v1.5`, 384 dims) runs on CPU; `ENABLE_CROSS_ENCODER_RERANKING=false` by default (keeps Render free-tier RAM under 512 MB).
- **OCR:** `deployment/docker/backend.Dockerfile` installs `tesseract-ocr` and `tesseract-ocr-eng`. On Render native Python runtime (`render.yaml`), if `tesseract` binary is absent, `backend/ingestion/ocr.py` safely returns `("", 0.0, True, [])` with `requires_human_verification=True` (no fabricated text or confidence).

---

## 5. Deployment Configuration Audit

- **`render.yaml`:** Validated against `Settings` production validator (`alembic upgrade head && exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1`, health check `/api/v1/health/ready`).
- **`frontend/vercel.json`:** Valid JSON; SPA fallback `/(.*) -> /index.html` and `/api/(.*) -> https://patient360-backend.onrender.com/api/$1`. *Note:* Hardcoded to `patient360-backend.onrender.com`; update if Render service name/URL differs.
- **`deployment/docker/backend.Dockerfile` & `frontend.Dockerfile`:** Multi-stage builds, non-root `appuser` (`backend.Dockerfile`), `nginx:1.27-alpine` + `nginx.conf.template` (`frontend.Dockerfile`).
- **`deployment/docker-compose.prod.yml`:** `docker compose config` exits `0` (warns on obsolete `version` key and unset `SECRET_KEY`/`GEMINI_API_KEY`), **but** fails `Settings.validate_production_safety()` unless `QDRANT_URL`, `QDRANT_API_KEY`, and HTTPS `CORS_ORIGINS` are supplied.
- **`.env.example`:** Lists `GEMINI_MODEL=gemini-3.5-flash-lite` (update to `gemini-2.5-flash-lite` to match `config.py` and `render.yaml`).

---

## 6. E2E & Automated Verification Summary

| Category | Suite / Command | Result |
| :--- | :--- | :--- |
| **Real Backend E2E (Unmocked)** | `npx playwright test e2e/live-backend.spec.ts` against `uvicorn` (`127.0.0.1:8000`, `LLM_PROVIDER=mock`) + Postgres (`5433`) + Qdrant (`6333`) | `2 passed (19.0s)` — Doctor RAG + Citations, Timeline, Research Studies, Agent Reject & Approve, Admin/Eval, Patient isolation, Registration RBAC |
| **Mocked UI E2E** | `frontend/e2e/{auth-workflows,clinical-rag,document-ingestion,patient-isolation,research-workflow}.spec.ts` | Stubbed via `page.route()` (not re-run; superseded locally by `live-backend.spec.ts`) |
| **Frontend Unit & Build** | `npm run type-check && npm run test && npm run build` | `0` TS errors; `7` files / `22` Vitest tests passed; Vite build `4.11s` |
| **Backend Static Analysis** | `ruff check backend tests evaluation scripts` + `mypy backend evaluation scripts` | `All checks passed!`; `0` errors in `101` files |
| **Backend Offline Suite** | `pytest --tb=short` | `237 passed, 3 skipped (26.00s)` |
| **Backend Live Infra Suite** | `RUN_LIVE_INFRA_TESTS=1 pytest tests/integration/test_phase2_live_infra.py tests/integration/test_phase3_live_services.py` | `9 passed (53.47s)` |
| **External Prod Services** | Neon Postgres, Qdrant Cloud, Gemini Live API | **Not executed** (awaiting explicit approval) |

---

## 7. Recommended Order of Remediation

1. **Commit & Align Git:** Review local changes, commit cleanly, and merge into `main` (reconciling with `origin/main`).
2. **Fix Minor Config Drift:** Update `.env.example` (`gemini-2.5-flash-lite`) and `docker-compose.prod.yml` (if Docker prod deployment is used).
3. **Decide Production OTP Strategy:** Either integrate an email provider (SMTP/Resend) or disable `/otp/request` in production and use `/auth/login` + admin-provisioned accounts.
4. **Provision & Verify External Services:** Set `PRODUCTION_ENVIRONMENT_VARIABLES.md` values in Render & Vercel, run `alembic upgrade head` against Neon, and run a single smoke check against `/api/v1/health/ready` and Gemini.

---

*Stopped after Phase 5 audit. Awaiting user review before any commits, pushes, or deployments.*
