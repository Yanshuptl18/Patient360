# Patient360 — Phase 9F External Infrastructure Readiness Audit Report

**Date:** 2026-12-16
**Project:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged)
**Previous phase:** Phase 9E.4 Independent Security Re-audit (CONDITIONALLY READY)
**Report:** `PHASE_9F_EXTERNAL_INFRASTRUCTURE_READINESS_REPORT.md`
**Mode:** READ-ONLY AUDIT ONLY — no source, test, configuration, or migration changes; no commit, push, deploy, or external service modification.

---

## 1. Executive summary

This audit evaluates Patient360's readiness for deployment to the target zero-cost staging architecture:

- **Frontend:** Vercel Hobby
- **Backend:** Render Free
- **PostgreSQL:** Neon Free
- **Vector database:** Qdrant Cloud Free
- **LLM:** Gemini API free tier

All application-level code changes from Phases 9A–9E.4 are complete and verified (362 backend tests passing, 4 skipped live-gated, 0 failures; Ruff clean; MyPy clean; frontend type-check/Vitest/build clean; Alembic single head unchanged).

The repository configuration is complete and internally consistent: `render.yaml`, `frontend/vercel.json`, `.env.example`, `deployment/docker-compose.prod.yml`, and `backend/core/config.py` all define the same zero-cost architecture with no mandatory paid dependency.

**No external service has been connected, created, or modified.** All external dependencies (Neon project, Qdrant Cloud cluster, Render web service, Vercel project, Gemini API key) remain **UNVERIFIED** because they require account credentials and actual infrastructure access, which is outside the scope of this read-only audit.

**Final verdict: CONDITIONALLY READY** — suitable for synthetic-data staging once external setup steps are completed and verified. Not yet ready for production because external deployment verification cannot be performed without account access.

---

## 2. Verified configuration

The following configuration has been inspected and confirmed internally consistent (read-only):

### `render.yaml` — Render Free web service blueprint

| Setting | Value | Notes |
|:---|:---|:---|
| `services[0].type` | `web` | Single web service |
| `services[0].runtime` | `python` | Python 3.11 |
| `services[0].region` | `oregon` | Render free-tier region |
| `services[0].plan` | `free` | ₹0/month, no disk |
| `services[0].branch` | `main` | Deploys from `main` |
| `services[0].buildCommand` | `pip install -r requirements.txt` | Installs Python dependencies |
| `services[0].startCommand` | `alembic upgrade head && exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1` | Runs migrations, then single-worker uvicorn |
| `services[0].healthCheckPath` | `/api/v1/health/ready` | Readiness probe |
| `services[0].disk` | *(absent)* | No persistent disk — correct for Render Free |
| `ENVIRONMENT` | `production` | Activates strict production validation |
| `DEBUG` | `false` | Required in production |
| `DEMO_MODE` | `false` | Disables demo seeding |
| `DEMO_ACCOUNTS_ENABLED` | `true` | Exposes five synthetic demo personas |
| `STORAGE_MODE` | `ephemeral` | No disk on Render Free |
| `STORAGE_LOCAL_PATH` | `/tmp/patient360_documents` | Ephemeral, lost on restart |
| `EPHEMERAL_STORAGE_ACKNOWLEDGED` | `true` | Explicitly acknowledged non-durable |
| `QDRANT_COLLECTION_NAME` | `patient360_chunks` | 384-dim Cosine |
| `LLM_PROVIDER` | `gemini` | Real provider, not mock |
| `ALLOW_MOCK_IN_PRODUCTION` | `false` | Mock rejected |
| `LLM_FALLBACK_TO_MOCK` | `false` | No silent fallback |
| `SECRET_KEY` | `generateValue: true` | Render-generated |
| `METRICS_AUTH_TOKEN` | `generateValue: true` | Render-generated |

**Required sync:false env vars** (must be set in Render dashboard, never committed):
- `DATABASE_URL` — Neon pooled PostgreSQL with `sslmode=require`
- `QDRANT_URL` — Qdrant Cloud cluster URL
- `QDRANT_API_KEY` — Qdrant Cloud API key
- `CORS_ORIGINS` — JSON array with the Vercel frontend origin
- `CORS_ORIGIN_REGEX` — anchored HTTPS regex for Vercel preview URLs
- `GEMINI_API_KEY` — Gemini API key
- `TRUSTED_PROXY_IPS` — optional; Render proxy addresses are dynamic/unpublished

### `frontend/vercel.json` — Vercel Hobby frontend

| Setting | Value | Notes |
|:---|:---|:---|
| `framework` | `vite` | Vite-based React SPA |
| `buildCommand` | `npm run build` | Runs `tsc && vite build` |
| `outputDirectory` | `dist` | Built static assets |
| `headers[0].source` | `/(.*)` | Applies to all routes |
| `headers[0].Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' https://patient360-backend.onrender.com; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'` | CSP allows same-origin + Render backend |
| `headers[0].X-Frame-Options` | `DENY` | Clickjacking protection |
| `headers[0].X-Content-Type-Options` | `nosniff` | MIME sniffing protection |
| `headers[0].Referrer-Policy` | `strict-origin-when-cross-origin` | Referrer privacy |
| `headers[0].Strict-Transport-Security` | `max-age=31536000; includeSubDomains` | HSTS for HTTPS |
| `rewrites[/api/(.*)]` | `https://patient360-backend.onrender.com/api/$1` | Proxies API to Render |
| `rewrites[/health]` | `https://patient360-backend.onrender.com/health` | Health endpoint proxy |
| `rewrites[/docs]` | `https://patient360-backend.onrender.com/api/v1/docs` | Swagger docs proxy |
| `rewrites[/openapi.json]` | `https://patient360-backend.onrender.com/api/v1/openapi.json` | OpenAPI proxy |
| `rewrites[/(.*)]` | `/index.html` | SPA fallback routing |

**Note:** `VITE_API_URL` is not set in `vercel.json`. The frontend reads it from `import.meta.env.VITE_API_URL` (`api.ts:32-33`) and falls back to empty string `''`, which means same-origin `/api` rewrites handle API calls when `VITE_API_URL` is unset. This matches the documented architecture.

### Backend production guardrails (`backend/core/config.py`)

| Validation | Production requirement | Status |
|:---|:---|:---|
| `ENVIRONMENT == "production"` | Required | Enforced |
| `DEBUG` | `false` | Enforced |
| `DEMO_MODE` | `false` | Enforced |
| `SECRET_KEY` | >= 32 chars, not default | Enforced |
| `DATABASE_URL` | `postgresql+` + `sslmode=require` | Enforced |
| `QDRANT_URL` and `QDRANT_API_KEY` | Non-empty | Enforced |
| `CORS_ORIGINS` | Explicit HTTPS origins, no `*`, no loopback | Enforced |
| `LLM_PROVIDER != "mock"` | Required | Enforced |
| `GEMINI_API_KEY` | Required when `gemini` | Enforced |
| `ALLOW_MOCK_IN_PRODUCTION` | `false` | Forced to false |
| `LLM_FALLBACK_TO_MOCK` | `false` | Forced to false |
| `STORAGE_MODE=persistent` | Requires `/var/data/` mount | Enforced |
| `STORAGE_MODE=ephemeral` | Requires safe absolute path | Enforced |

### Alembic migrations

| Check | Result |
|:---|:---|
| `alembic heads` | `3f7a9c1d2e40 (head)` — single head |
| `alembic history` | 5 linear revisions: `<base>` → `d676e66d42c9` → `c9d29162d685` → `81482697eea8` → `9a1b2c3d4e5f` → `3f7a9c1d2e40` |
| `alembic check` (isolated SQLite) | "No new upgrade operations detected" — metadata parity |
| `alembic check` (live PostgreSQL) | Not run — local DB unavailable |

### Docker Compose (`deployment/docker-compose.prod.yml`)

| Service | Image | Notes |
|:---|:---|:---|
| `postgres` | `postgres:16-alpine` | Required env: `POSTGRES_PASSWORD` (no default) |
| `qdrant` | `qdrant/qdrant:latest` | Required env: `QDRANT__SERVICE__API_KEY` (no default); no published ports |
| `backend` | Multi-stage Dockerfile | Required env: `POSTGRES_PASSWORD`, `QDRANT_API_KEY`, `SECRET_KEY`, `GEMINI_API_KEY` (all `?`-required) |
| `frontend` | Multi-stage Dockerfile | Builds Vite app, serves via nginx |

**Validation result:** `docker compose config` exits 0 with required secrets; exits 1 with clear "must be set" errors when secrets are missing.

### No committed secrets

A search of all tracked files for secret-like patterns (API keys, private keys, database credentials with embedded passwords) found only:
- `tests/integration/test_neon_postgres_compatibility.py:20` — a clearly fake example URL used for `normalize_database_url` testing
- `tests/integration/test_phase2_clean_config.py:32,51` — `AIzaSyTestKeyForConfigValidation12345` — obviously fake test key
- `tests/unit/test_security_hardening.py:25` — `AIzaSyD3x_SAMPLE_API_KEY_1234567890` — obviously fake sample key

No real secrets, API keys, or credentials are committed to Git.

---

## 3. Unverified external dependencies

The following external services must be provisioned and configured before deployment. **None have been accessed, created, or modified** during this audit. All statuses below are **UNVERIFIED** pending actual account access.

### Neon Free — PostgreSQL

| Item | Requirement | Status |
|:---|:---|:---|
| Service | Neon Free project | UNVERIFIED |
| Connection string | `postgresql+psycopg2://<user>:<pass>@<neon-host>/<db>?sslmode=require` | UNVERIFIED |
| TLS | `sslmode=require` enforced by backend at startup | Enforced in code; live connection UNVERIFIED |
| Compute | Autoscaling up to 2 CU; scales to zero after 5 min idle | UNVERIFIED |
| Storage | 1 GB per project | UNVERIFIED |
| Egress | 5 GB per project per month | UNVERIFIED |
| CU-hours | 100 per project per month | UNVERIFIED |
| PITR / backups | 6-hour instant restore window; 1 manual snapshot | UNVERIFIED |

**Migration procedure:** Run `alembic upgrade head` against the Neon DATABASE_URL. This is part of the Render `startCommand`. Do not run against a production database without approval.

**Connection pooling:** Neon pooled connection string with `sslmode=require` required. Backend uses SQLAlchemy `pool_pre_ping`, `pool_size=5`, `max_overflow=10`, `pool_recycle=300`.

**Backup limitation:** No automated backups on Neon Free. Manual `pg_dump` recommended before destructive operations. 6-hour restore window only.

### Qdrant Cloud Free — Vector database

| Item | Requirement | Status |
|:---|:---|:---|
| Cluster | Qdrant Cloud Free tier | UNVERIFIED |
| Resources | 1 node, 0.5 vCPU, 1 GB RAM, 4 GB disk | UNVERIFIED |
| Collection | `patient360_chunks` | UNVERIFIED |
| Dimensions | 384 | Configured in code (`EMBEDDING_DIMENSIONS=384`) |
| Distance | Cosine | Configured in code (`Distance.COSINE`) |
| Payload indexes | `patient_id` (KEYWORD), `document_id` (KEYWORD) | Created in code on collection creation |
| API key | `QDRANT_API_KEY` required by backend | UNVERIFIED |
| Inactivity policy | Suspended after 1 week, deleted after 4 weeks | UNVERIFIED |
| Backups | Manual snapshots via API only | UNVERIFIED |

**Collection creation:** The backend creates the collection automatically in non-production. In production, a missing collection causes startup to fail with `VECTOR_COLLECTION_MISSING` (503). The collection must be pre-created or created via the Qdrant Cloud dashboard/API before first deploy.

**Vector capacity:** ~1M vectors of 768 dimensions estimated for the free tier's 4 GB disk. At 384 dimensions, capacity is roughly 2M vectors before disk pressure. The demo dataset is small (~10 documents), well within limits.

### Render Free — Backend web service

| Item | Requirement | Status |
|:---|:---|:---|
| Plan | Free | Configured in `render.yaml` |
| Instance | 0.1 CPU, 512 MB RAM | Configured |
| Workers | 1 | `--workers 1` in start command |
| Disk | None (ephemeral `/tmp` only) | No `disk:` block in `render.yaml` |
| Spin-down | After 15 min idle | Render Free behavior; ~1 min cold start |
| Instance hours | 750 per workspace per month | UNVERIFIED |
| Outbound bandwidth | Monthly included amount | UNVERIFIED |
| Build minutes | Monthly included amount | UNVERIFIED |
| Service-initiated traffic | May be suspended if uncommonly high | UNVERIFIED |

**Health check:** `/api/v1/health/ready` — returns HTTP 503 when any core component (database, vector store, storage, ingestion queue) is degraded.

**Build:** `pip install -r requirements.txt` — installs all Python dependencies including `qdrant-client`, `fastembed`, `langgraph`, etc.

**Start command:** `alembic upgrade head && exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1` — runs migrations then starts single-worker uvicorn.

### Vercel Hobby — Frontend

| Item | Requirement | Status |
|:---|:---|:---|
| Plan | Hobby (free) | Configured in `frontend/vercel.json` |
| Build | `npm run build` → `dist/` | Verified locally |
| Rewrites | `/api/*` → Render backend | Configured |
| Headers | CSP, HSTS, frame denial, nosniff, referrer | Configured in `vercel.json` |
| Deployments/day | 100 | UNVERIFIED |
| Function invocations | 1M per month | UNVERIFIED |
| CDN requests | 1M per month | UNVERIFIED |

**Frontend URL:** The `vercel.json` CSP `connect-src` allows `https://patient360-backend.onrender.com`. If the Render service hostname changes, both `vercel.json` rewrites and CSP must be updated.

**Note:** The README mentions two existing Vercel projects (`frontend-roan-two-11.vercel.app` and `patient360-smoky.vercel.app`). These were not accessed or modified during this audit.

### Gemini API free tier — LLM

| Item | Requirement | Status |
|:---|:---|:---|
| Provider | `gemini` | Configured (`LLM_PROVIDER=gemini`) |
| Model | `gemini-2.5-flash-lite` | Configured |
| API key | `GEMINI_API_KEY` required | UNVERIFIED |
| Rate limits | Model-specific; viewable in AI Studio | UNVERIFIED |
| Daily quota | RPD resets at midnight Pacific | UNVERIFIED |
| Content policy | Free-tier content may be used to improve Google products | UNVERIFIED |

**Production guardrails:** `ALLOW_MOCK_IN_PRODUCTION=false`, `LLM_FALLBACK_TO_MOCK=false` — mock LLM is strictly rejected in production. If Gemini is unavailable, the LLM health check returns DOWN and the readiness endpoint returns 503.

**No paid Gemini call:** This audit made zero calls to the Gemini API.

---

## 4. Required environment variables (names only, never values)

### Render backend service (`render.yaml`)

| Variable | Required | Format / Notes |
|:---|:---|:---|
| `ENVIRONMENT` | Yes | `production` |
| `DEBUG` | Yes | `false` |
| `DEMO_MODE` | Yes | `false` |
| `DEMO_ACCOUNTS_ENABLED` | Yes | `true` (synthetic demo only) |
| `DATABASE_URL` | Yes | `postgresql+psycopg2://<user>:<pass>@<neon-host>/<db>?sslmode=require` |
| `QDRANT_URL` | Yes | `https://<cluster-id>.<region>.cloud.qdrant.io:6333` |
| `QDRANT_API_KEY` | Yes | Qdrant Cloud API key |
| `QDRANT_COLLECTION_NAME` | Yes | `patient360_chunks` |
| `CORS_ORIGINS` | Yes | JSON array of HTTPS frontend origins |
| `CORS_ORIGIN_REGEX` | Optional | Anchored `^https://` regex for preview URLs |
| `LLM_PROVIDER` | Yes | `gemini` |
| `GEMINI_API_KEY` | Yes | Sent via `x-goog-api-key` header |
| `GEMINI_MODEL` | Yes | `gemini-2.5-flash-lite` |
| `ALLOW_MOCK_IN_PRODUCTION` | Yes | `false` |
| `LLM_FALLBACK_TO_MOCK` | Yes | `false` |
| `STORAGE_MODE` | Yes | `ephemeral` |
| `STORAGE_LOCAL_PATH` | Yes | `/tmp/patient360_documents` |
| `EPHEMERAL_STORAGE_ACKNOWLEDGED` | Yes | `true` |
| `HF_HUB_DISABLE_XET` | Yes | `1` |
| `TRUSTED_PROXY_IPS` | No | Render proxy addresses are dynamic/unpublished |
| `METRICS_AUTH_TOKEN` | Yes | Render-generated (`generateValue: true`) |
| `SECRET_KEY` | Yes | Render-generated (`generateValue: true`) |

### Vercel frontend (`frontend/vercel.json`)

| Variable | Required | Format / Notes |
|:---|:---|:---|
| `VITE_API_URL` | Optional | Empty when using same-origin `/api/*` rewrites; otherwise `https://<render-service>.onrender.com` |

### Local development (`.env.example`)

Same variables as above, with development defaults. Never commit `.env`.

---

## 5. Exact manual dashboard setup instructions

These steps must be performed by a human with access to the provider accounts. **No external service was accessed or modified during this audit.**

### Step 1: Neon Free — PostgreSQL

1. Create a Neon account and project (Free tier).
2. Create a database with a pooled connection string.
3. Copy the pooled connection string and append `?sslmode=require`.
4. Record `DATABASE_URL` for Render configuration.
5. Note the project's 1 GB storage and 100 CU-hour/month limits.

### Step 2: Qdrant Cloud Free — Vector database

1. Create a Qdrant Cloud account and cluster (Free tier).
2. Note the cluster URL (`QDRANT_URL`).
3. Create an API key (`QDRANT_API_KEY`).
4. Create collection `patient360_chunks` with 384 dimensions and Cosine distance.
5. Create payload indexes for `patient_id` and `document_id` (KEYWORD).
6. Record the cluster URL and API key for Render configuration.
7. Note the 4 GB disk, 1 GB RAM, and 1-week inactivity suspension policy.

### Step 3: Render Free — Backend web service

1. Create a Render account and Web Service from `render.yaml`.
2. Connect the GitHub repository (`Yanshuptl18/Patient360`, branch `main`).
3. Set all `sync:false` environment variables in the Render dashboard:
   - `DATABASE_URL` (from Neon)
   - `QDRANT_URL` (from Qdrant Cloud)
   - `QDRANT_API_KEY` (from Qdrant Cloud)
   - `CORS_ORIGINS` (the Vercel frontend origin as a JSON array)
   - `CORS_ORIGIN_REGEX` (if using Vercel preview URLs)
   - `GEMINI_API_KEY` (from Gemini)
   - `TRUSTED_PROXY_IPS` (optional; leave empty for safe default)
4. Confirm `plan: free` and no `disk:` block.
5. Confirm health check path is `/api/v1/health/ready`.
6. Trigger the first deploy.
7. Verify `/api/v1/health/ready` returns `HEALTHY` with all components UP.

### Step 4: Vercel Hobby — Frontend

1. Create a Vercel account and import the `frontend/` directory.
2. Set build command to `npm run build` and output directory to `dist`.
3. Confirm `vercel.json` rewrites point to the correct Render backend URL.
4. If `VITE_API_URL` is needed, set it to the Render backend URL; otherwise leave unset for same-origin rewrites.
5. Deploy and verify the frontend loads and API calls reach Render.
6. If the Render hostname differs from `patient360-backend.onrender.com`, update both `vercel.json` rewrites and the CSP `connect-src`.

### Step 5: Gemini API — LLM

1. Create a Google AI Studio account and project.
2. Create an API key (`GEMINI_API_KEY`).
3. Confirm access to `gemini-2.5-flash-lite` on the Free tier.
4. Record the API key for Render configuration.
5. Note rate limits from AI Studio (model-specific, not guaranteed).

### Step 6: Post-deployment verification

After all services are configured:

1. `GET /api/v1/health/ready` — all components UP.
2. All five demo logins (doctor, nurse, hospital_admin, patient, system_admin).
3. Download a curated PDF and compare SHA-256.
4. Run one grounded RAG query with citations.
5. Confirm `python -m backend.demo.restore` reports `already_present` for all curated documents.
6. Confirm `DEMO_ACCOUNTS_ENABLED=true` and destructive patient deletion is disabled.

---

## 6. Zero-cost architecture limitations

| Component | Limitation | Impact | Mitigation |
|:---|:---|:---|:---|
| Render Free | Spins down after 15 min idle; ~1 min cold start | First request after inactivity is slow | Acceptable for demo |
| Render Free | Ephemeral `/tmp` filesystem lost on restart/redeploy | User uploads disappear; curated PDFs auto-restored | UI discloses; curated PDFs restored at startup |
| Render Free | 750 instance-hours per workspace per month | Service suspended when exhausted | Monitor usage; one worker only |
| Render Free | No persistent disk | No durable user uploads | Documented as non-durable |
| Neon Free | 1 GB storage per project | Small demo data fits; no large document archives | Demo data is synthetic and small |
| Neon Free | 100 CU-hours per project per month | Compute suspended when exhausted | Scale to zero after 5 min idle |
| Neon Free | 5 GB egress per project per month | Compute returns HTTP 402 when exceeded | Monitor egress; demo traffic is low |
| Neon Free | 6-hour PITR window; 1 manual snapshot | No automated backups | Manual `pg_dump` before destructive ops |
| Qdrant Cloud Free | Suspended after 1 week inactive; deleted after 4 weeks | Vectors unavailable until reactivated | Reactivate cluster; vectors rebuildable from SQL |
| Qdrant Cloud Free | 4 GB disk; 1 GB RAM | Limited vector capacity | Demo dataset is small |
| Qdrant Cloud Free | Manual API snapshots only | No automated backups | Vectors rebuildable from PostgreSQL chunks |
| Vercel Hobby | 100 deployments/day; pauses on quota exceed | Deployment pauses until next period | Monitor usage |
| Gemini Free | Model-specific rate limits (RPM/TPM/RPD) | 429 errors when exceeded | Implement retry/backoff; not called in this audit |
| All free tiers | Eligibility ≠ unlimited usage | Service can degrade or suspend | Monitor provider dashboards |

**Key architectural principle:** All free-tier services are treated as reconstructable. The synthetic demo database is disposable; curated PDFs live in Git; vectors are rebuildable from PostgreSQL. No free-tier service is treated as a backup.

---

## 7. Backup and recovery assessment

| Asset | Primary location | Backup mechanism | Recovery procedure | Automated? |
|:---|:---|:---|:---|:---|
| PostgreSQL metadata | Neon Free | 6-hour instant restore; 1 manual snapshot | `pg_dump` restore; re-seed with `scripts/seed_demo_data.py` | No |
| Synthetic PDFs | Git (`demo_data/documents`) | Repository | Re-clone repository | Yes (Git) |
| User uploads | Render `/tmp` (ephemeral) | None | Not recoverable | No |
| Qdrant vectors | Qdrant Cloud Free | Manual API snapshots | Rebuild from PostgreSQL chunks | No |
| Embeddings | Recomputable from SQL chunks | FastEmbed `BAAI/bge-small-en-v1.5` | Re-embed via `resync_demo_vectors` or startup | Yes (startup when empty) |
| Migrations | Alembic (Git) | Repository | `alembic upgrade head` | Yes (startup) |

**Recovery time objectives (RTO):**
- Full demo restoration: minutes (re-seed + restore binaries + re-sync vectors)
- Vector-only restoration: seconds (startup auto-syncs when collection empty)
- Schema restoration: seconds (`alembic upgrade head`)

**Recovery point objectives (RPO):**
- Synthetic demo data: 0 (re-seedable from repository)
- User uploads: undefined (not durable; disclosed as temporary)
- Vectors: 0 (rebuildable from SQL)

**Backup strategy for ₹0:** Keep the synthetic demo database disposable and reconstructable. Take manual `pg_dump` before destructive operations. Never treat free-tier managed services as a backup.

---

## 8. Staging test plan (synthetic data only)

All tests use synthetic patient data (MRN SYNTH-10001 through SYNTH-10004) and curated demo documents. No real patient data. No destructive tests against external services.

### Phase 1: Infrastructure readiness

| # | Test | Expected result | Method |
|:---|:---|:---|:---|
| 1 | `GET /api/v1/health/ready` | All components UP; HTTP 200 | curl or browser |
| 2 | `GET /api/v1/health/live` | `{"status": "alive", ...}` | curl or browser |
| 3 | `GET /api/v1/health/release` | Shows `storage_mode: ephemeral`, `llm_provider: gemini` | curl or browser |
| 4 | `GET /api/v1/auth/demo-roles` | Five roles; `demo_mode: true` | curl or browser |

### Phase 2: Authentication and session security

| # | Test | Expected result | Method |
|:---|:---|:---|:---|
| 5 | Login as Doctor | 200; access + refresh tokens | Frontend demo selector |
| 6 | Login as Nurse | 200; access + refresh tokens | Frontend demo selector |
| 7 | Login as Hospital Admin | 200; access + refresh tokens | Frontend demo selector |
| 8 | Login as Patient | 200; access + refresh tokens | Frontend demo selector |
| 9 | Login as System Admin | 200; access + refresh tokens | Frontend demo selector |
| 10 | Invalid demo role key | 400 `INVALID_DEMO_ROLE` | API call with `role_key: "root"` |
| 11 | Demo login rate limit | 429 after limit exceeded | Rapid repeated requests |
| 12 | Refresh token rotation | New refresh token issued; old `jti` revoked | Call `/auth/refresh` twice |
| 13 | Refresh token reuse | Family revoked; 401 on reuse | Present same refresh token twice |
| 14 | Logout revokes session | Refresh token rejected after logout | Logout, then refresh |
| 15 | Expired token rejected | 401 `Token has expired` | Wait for expiry (30 min access) |

### Phase 3: Patient isolation

| # | Test | Expected result | Method |
|:---|:---|:---|:---|
| 16 | Patient accesses own records | 200; Eleanor Vance (SYNTH-10001) only | Patient login; list documents |
| 17 | Patient accesses another patient | 403 | Patient login; request SYNTH-10002 |
| 18 | Doctor accesses cohort | 200; all authorized patients | Doctor login; list patients |
| 19 | Doctor accesses unauthorized patient | 403 | Doctor login; request ungranted patient |
| 20 | Nurse accesses cohort | 200; all authorized patients | Nurse login; list patients |
| 21 | Hospital Admin platform-wide | 200; all patients | Hospital Admin login; list patients |
| 22 | System Admin platform-wide | 200; all patients | System Admin login; list patients |
| 23 | Cross-patient vector search | Only authorized patient's chunks | Vector search with `patient_id` |
| 24 | Vector search without `patient_id` | 422 | API call omitting `patient_id` |
| 25 | Research library read-only | 200; research papers accessible | Any authenticated user |

### Phase 4: Document operations

| # | Test | Expected result | Method |
|:---|:---|:---|:---|
| 26 | Download curated PDF | 200; SHA-256 matches metadata | Patient login; download |
| 27 | Upload synthetic PDF | 202; document created | Authorized user; upload |
| 28 | Upload exceeds 25 MB | 413 `FILE_TOO_LARGE` | Upload oversized file |
| 29 | Upload non-PDF | 400 `INVALID_DOCUMENT` | Upload text file |
| 30 | Delete own document | 200; soft delete | Authorized user; delete |
| 31 | Delete another's document | 403 | User without write permission |
| 32 | Binary not overwritten on restore | Existing bytes unchanged | Simulate restart; check file |

### Phase 5: RAG and retrieval

| # | Test | Expected result | Method |
|:---|:---|:---|:---|
| 33 | RAG query with evidence | 200; answer with citations | Patient login; query |
| 34 | Citation points to real document | Citation `(document_id, page)` exists | Verify citation |
| 35 | Empty evidence → abstention | Answer states insufficient evidence | Query with no matching docs |
| 36 | Deleted document not cited | No citations from deleted doc | Delete doc; query |
| 37 | Hybrid retrieval | Dense + BM25 + RRF results | Vector search endpoint |
| 38 | Agent HITL gate | Pauses at `awaiting_approval` | Agent workflow |

### Phase 6: Frontend-to-backend communication

| # | Test | Expected result | Method |
|:---|:---|:---|:---|
| 39 | Vercel frontend loads | 200; SPA renders | Browser |
| 40 | API call via `/api` rewrite | 200; backend responds | Frontend → Vercel → Render |
| 41 | CSP blocks inline scripts | No `'unsafe-eval'` violations | Browser console |
| 42 | Auth-expired event on 401 | Token cleared; redirect to login | Expired token; API call |

### Phase 7: Failure and recovery

| # | Test | Expected result | Method |
|:---|:---|:---|:---|
| 43 | Qdrant unavailable | Readiness degraded; 503 | Simulate Qdrant down |
| 44 | Neon unavailable | Readiness degraded; 503 | Simulate DB down |
| 45 | Storage not acknowledged | Readiness DOWN | `EPHEMERAL_STORAGE_ACKNOWLEDGED=false` |
| 46 | Demo binary restoration | Missing PDF restored; existing not overwritten | `python -m backend.demo.restore` |
| 47 | Vector re-sync on empty collection | Vectors rebuilt from SQL | Empty Qdrant; restart backend |

---

## 9. Blockers and remediation recommendations

### Blocking items (must be resolved before staging)

| ID | Blocker | Remediation |
|:---|:---|:---|
| B-01 | Neon project not created | Create Neon Free project; obtain pooled `DATABASE_URL` with `sslmode=require` |
| B-02 | Qdrant cluster not created | Create Qdrant Cloud Free cluster; create `patient360_chunks` collection; obtain API key |
| B-03 | Render service not configured | Create Render Web Service from `render.yaml`; set all `sync:false` env vars |
| B-04 | Vercel project not configured | Import `frontend/`; confirm rewrites and CSP; set `VITE_API_URL` if needed |
| B-05 | Gemini API key not configured | Create Google AI Studio project; obtain API key; set in Render |
| B-06 | `CORS_ORIGINS` not set | Set to the Vercel frontend origin in Render dashboard |

### Non-blocking recommendations

| ID | Recommendation | Priority |
|:---|:---|:---|
| R-01 | Monitor Render instance-hours (750/month) | Medium |
| R-02 | Monitor Neon CU-hours and storage (100 CU-hours, 1 GB) | Medium |
| R-03 | Monitor Qdrant disk usage (4 GB limit) | Low |
| R-04 | Take manual `pg_dump` before destructive operations | Medium |
| R-05 | Reactivate Qdrant cluster weekly to avoid suspension | Low |
| R-06 | Consider HttpOnly cookie migration before real patient data | Low (not for demo) |
| R-07 | Consolidate duplicate Vercel projects | Low |

### External verification required (cannot be done without accounts)

| Item | Description |
|:---|:---|
| V-01 | Live Qdrant cluster connectivity and API key authentication |
| V-02 | Live Neon PostgreSQL connectivity with `sslmode=require` |
| V-03 | Live Render readiness endpoint returning `HEALTHY` |
| V-04 | Live Vercel frontend serving with security headers |
| V-05 | Live Gemini API connectivity |
| V-06 | Alembic `alembic check` against live PostgreSQL |
| V-07 | Deployed PDF download SHA-256 verification |
| V-08 | Deployed RAG query with citations |

---

## 10. Final verdict

**CONDITIONALLY READY** for synthetic-data staging deployment.

### Rationale

The repository configuration is complete, internally consistent, and locally verified:

- All application code changes from Phases 9A–9E.4 are implemented and tested (362 backend tests passing, 0 failures).
- Ruff clean; MyPy clean (102 source files); frontend type-check/Vitest/build clean.
- Alembic single head with metadata parity on isolated SQLite.
- Docker Compose validates with required secrets; fails clearly without them.
- No committed secrets; no paid dependencies; zero-cost architecture confirmed.
- All security fixes (F-01 through F-04, NEW-01 through NEW-03) independently verified.

### Conditions remaining (external setup)

The following **must** be completed by a human with provider account access before the staging deployment is usable:

1. Create Neon Free project and obtain `DATABASE_URL` with `sslmode=require`.
2. Create Qdrant Cloud Free cluster, `patient360_chunks` collection, and API key.
3. Create Render Web Service from `render.yaml` and set all environment variables.
4. Import `frontend/` to Vercel Hobby and confirm rewrites/headers.
5. Create Google AI Studio project and obtain Gemini API key.
6. Set `CORS_ORIGINS` to the Vercel frontend origin.
7. Run post-deployment verification (Section 8 of this report).

### Not claimed

- No external service was accessed, created, or modified during this audit.
- No deployed-layer verification (live headers, readiness, Qdrant/Neon parity) was performed.
- Production readiness is **not** claimed; free-tier durability limits are documented.
- No real patient data was or will be used; the deployment is synthetic-data only.

---

## Git safety confirmation

- Branch: `main` (unchanged)
- HEAD: `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged, matches expected)
- Staged: none
- Commits: none; Pushes: none; Deploys: none; Resets: none
- Prior modifications and all reports preserved (52 modified tracked files, 40 untracked entries)
- Only new file in this phase: `PHASE_9F_EXTERNAL_INFRASTRUCTURE_READINESS_REPORT.md`
- No source code, test, configuration, or migration was modified during this audit

Final `git status --short` was captured at the start of this audit and remains unchanged.


| Setting | Value | Notes |
|:---|:---|:---|
| `framework` | `vite` | Vite-based React SPA |
| `buildCommand` | `npm run build` | Runs `tsc && vite build` |
| `outputDirectory` | `dist` | Built static assets |
| `headers[0].source` | `/(.*)` | Applies to all routes |
| `headers[0].Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' https://patient360-backend.onrender.com; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'` | CSP allows same-origin + Render backend |
| `headers[0].X-Frame-Options` | `DENY` | Clickjacking protection |
| `headers[0].X-Content-Type-Options` | `nosniff` | MIME sniffing protection |
| `headers[0].Referrer-Policy` | `strict-origin-when-cross-origin` | Referrer privacy |
| `headers[0].Strict-Transport-Security` | `max-age=31536000; includeSubDomains` | HSTS for HTTPS |
| `rewrites[/api/(.*)]` | `https://patient360-backend.onrender.com/api/$1` | Proxies API to Render |
| `rewrites[/health]` | `https://patient360-backend.onrender.com/health` | Health endpoint proxy |
| `rewrites[/docs]` | `https://patient360-backend.onrender.com/api/v1/docs` | Swagger docs proxy |
| `rewrites[/openapi.json]` | `https://patient360-backend.onrender.com/api/v1/openapi.json` | OpenAPI proxy |
| `rewrites[/(.*)]` | `/index.html` | SPA fallback routing |

**Note:** `VITE_API_URL` is not set in `vercel.json`. The frontend reads it from `import.meta.env.VITE_API_URL` (`api.ts:32-33`) and falls back to empty string `''`, which means same-origin `/api` rewrites handle API calls when `VITE_API_URL` is unset. This matches the documented architecture.

### Backend production guardrails (`backend/core/config.py`)

| Validation | Production requirement | Status |
|:---|:---|:---|
| `ENVIRONMENT == "production"` | Required | Enforced |
| `DEBUG` | `false` | Enforced |
| `DEMO_MODE` | `false` | Enforced |
| `SECRET_KEY` | >= 32 chars, not default | Enforced |
| `DATABASE_URL` | `postgresql+` + `sslmode=require` | Enforced |
| `QDRANT_URL` and `QDRANT_API_KEY` | Non-empty | Enforced |
| `CORS_ORIGINS` | Explicit HTTPS origins, no `*`, no loopback | Enforced |
| `LLM_PROVIDER != "mock"` | Required | Enforced |
| `GEMINI_API_KEY` | Required when `gemini` | Enforced |
| `ALLOW_MOCK_IN_PRODUCTION` | `false` | Forced to false |
| `LLM_FALLBACK_TO_MOCK` | `false` | Forced to false |
| `STORAGE_MODE=persistent` | Requires `/var/data/` mount | Enforced |
| `STORAGE_MODE=ephemeral` | Requires safe absolute path | Enforced |

### Alembic migrations

| Check | Result |
|:---|:---|
| `alembic heads` | `3f7a9c1d2e40 (head)` — single head |
| `alembic history` | 5 linear revisions: `<base>` → `d676e66d42c9` → `c9d29162d685` → `81482697eea8` → `9a1b2c3d4e5f` → `3f7a9c1d2e40` |
| `alembic check` (isolated SQLite) | "No new upgrade operations detected" — metadata parity |
| `alembic check` (live PostgreSQL) | Not run — local DB unavailable |

### Docker Compose (`deployment/docker-compose.prod.yml`)

| Service | Image | Notes |
|:---|:---|:---|
| `postgres` | `postgres:16-alpine` | Required env: `POSTGRES_PASSWORD` (no default) |
| `qdrant` | `qdrant/qdrant:latest` | Required env: `QDRANT__SERVICE__API_KEY` (no default); no published ports |
| `backend` | Multi-stage Dockerfile | Required env: `POSTGRES_PASSWORD`, `QDRANT_API_KEY`, `SECRET_KEY`, `GEMINI_API_KEY` (all `?`-required) |
| `frontend` | Multi-stage Dockerfile | Builds Vite app, serves via nginx |

**Validation result:** `docker compose config` exits 0 with required secrets; exits 1 with clear "must be set" errors when secrets are missing.

### No committed secrets

A search of all tracked files for secret-like patterns (API keys, private keys, database credentials with embedded passwords) found only:
- `tests/integration/test_neon_postgres_compatibility.py:20` — a clearly fake example URL used for `normalize_database_url` testing
- `tests/integration/test_phase2_clean_config.py:32,51` — `AIzaSyTestKeyForConfigValidation12345` — obviously fake test key
- `tests/unit/test_security_hardening.py:25` — `AIzaSyD3x_SAMPLE_API_KEY_1234567890` — obviously fake sample key

No real secrets, API keys, or credentials are committed to Git.

---
