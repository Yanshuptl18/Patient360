# Patient360 — Production Deployment & Verification Checklist

## Status Legend
- **Verified:** Directly tested with passing output in Phases 1–5.
- **Partially Verified:** Verified locally or via config simulation, with explicit caveat.
- **Not Verified / Blocked Pending Approval:** Requires external service credentials, live deploy, or explicit user approval.

---

## Checklist

| Item | Status | Evidence / Blocker |
| :--- | :--- | :--- |
| **1. Production secrets & JWT unification** | **Verified** | `Settings.jwt_signing_secret` + `validate_production_safety()` (`test_phase1_security.py`, `test_phase2_clean_config.py`). |
| **2. OTP code suppression & RBAC registration guard** | **Verified** | `dev_otp=None` in prod; privileged roles blocked with `403` (`test_phase1_security.py`). |
| **3. Demo endpoints disabled in production** | **Verified** | `/seed-demo-users`, `/demo-login`, `/demo-roles` gated (`test_phase1_security.py`). |
| **4. Production OTP disablement (no email provider)** | **Verified** | `/otp/request` and `/otp/verify` return `503 OTP_UNAVAILABLE` in production (`test_phase5_1_remediation.py`, `otp_unavailable.test.tsx`); password login preserved. |
| **5. Alembic migrations on PostgreSQL** | **Verified (Local PG 16)** | `alembic upgrade head` -> `downgrade base` -> `upgrade head` + `compare_metadata() == []` on local Docker PG 16. |
| **6. Live Neon PostgreSQL connectivity & migrations** | **Blocked Pending Approval** | Not connected per Phase 5 no-remote-DB restriction. |
| **7. Qdrant 384-dim Cosine collection & FastEmbed** | **Verified (Local Qdrant)** | `BAAI/bge-small-en-v1.5` + `QdrantVectorStore` CRUD verified on `localhost:6333`. |
| **8. Live Qdrant Cloud connectivity** | **Blocked Pending Approval** | Not connected per Phase 5 no-remote-Qdrant restriction. |
| **9. `render.yaml` Settings validation** | **Verified (Simulated)** | `Settings(...)` with `render.yaml` production values passed `validate_production_safety()`. |
| **10. Live Gemini API (`gemini-2.5-flash-lite`)** | **Blocked Pending Approval** | Config & header auth (`x-goog-api-key`) verified via unit tests; no paid API calls made. |
| **11. OCR on scanned PDFs** | **Partially Verified** | Safe empty/unverified fallback (`0.0`, `requires_human_verification=True`) verified; `backend.Dockerfile` installs `tesseract-ocr`, but Render native Python runtime (`render.yaml`) lacks `tesseract`. |
| **12. Frontend TypeScript, Vitest & Vite Build** | **Verified** | `tsc --noEmit` (`0` errors), `vitest` (`22 passed`), `vite build` (`4.11s`). |
| **13. Unmocked Live-Backend Playwright E2E** | **Verified (Local Stack)** | `e2e/live-backend.spec.ts` (`2 passed in 19.0s` against `uvicorn` + PG `5433` + Qdrant `6333`). |
| **14. Git branch alignment & push to `main`** | **Blocked Pending Approval** | Changes remain uncommitted on `fix-workspaces-test`; `main` diverges from `origin/main`. |
| **15. `docker-compose.prod.yml` & `.env.example` cleanup** | **Verified** | `.env.example` uses `gemini-2.5-flash-lite`; `docker-compose.prod.yml` aligned with `Settings.validate_production_safety()` and passes `docker compose config --quiet`. |

---

## Pre-Deploy Sign-Off Steps (When Approved)
1. Commit verified Phase 1–5 changes, reconcile `main` with `origin/main`, and push.
2. Configure all variables in `PRODUCTION_ENVIRONMENT_VARIABLES.md` on Render & Vercel.
3. Deploy Render backend -> verify `GET /api/v1/health/ready` returns `200 HEALTHY` (`database`, `vector_store`, `storage`, `llm_provider` all `UP`).
4. Deploy Vercel frontend -> verify `https://<your-app>.vercel.app` loads `OPERATIONAL` status and `/api/v1/auth/demo-roles` returns `demo_mode: false`.
