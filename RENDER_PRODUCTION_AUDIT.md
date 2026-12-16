# Render Production Audit

**Audit date:** 2026-12-15
**Service:** `patient360-backend`
**URL:** [https://patient360-backend.onrender.com](https://patient360-backend.onrender.com)

## Live service configuration

| Field | Observed | Result |
|---|---|---|
| Runtime/region/plan | Python 3, Oregon, Free | Observed in dashboard |
| Repository/branch | `Yanshuptl18/Patient360`, `main` | Observed |
| Build command | `pip install -r requirements.txt` | Correct dependency install command |
| Start command | `python scripts/seed_demo_data.py && uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1` | **FAIL** — live command still runs demo seeding before serving |
| Health check | `/health` | **LIVENESS ONLY** — detailed readiness is not deployed |
| Environment variable names | `DATABASE_URL`, `DEBUG`, `DEMO_MODE`, `ENVIRONMENT`, `LLM_PROVIDER`, `SECRET_KEY`, `STORAGE_LOCAL_PATH` | Names inspected; secret values were not exposed |
| Qdrant/CORS variables | No `QDRANT_URL`, `QDRANT_API_KEY`, or `CORS_ORIGINS` shown | **FAIL** |
| Worker | No separate worker service found; jobs use in-process thread pool | **BLOCKED** for durable processing |
| Persistent storage | No persistent disk shown; service is on Free plan | **FAIL** — local storage is not durable; Render reports disks are unsupported on Free compute |

## Live endpoint and logs

- `GET /health` returns `{"status":"OK","version":"0.1.0"}`.
- `GET /api/v1/health/ready` returns `404` on the currently deployed revision.
- `GET /api/v1/health/live` has not yet been deployed; the old `GET /health` returns `{"status":"OK","version":"0.1.0"}` and checks liveness only.
- `GET /api/v1/health` reports `status: HEALTHY`, but also reports SQLite as the database, an embedded Qdrant substitute with **0 vectors**, writable files under `/opt/render/project/src/storage/documents`, and a mock LLM. Treat the health status as a false positive; those components do not satisfy the production architecture.
- Render application logs show Qdrant connection refused and fallback to in-memory embedded vectors.
- The service dashboard displayed live revision `9862725`. The latest deployment of merged commit `c5a9724` failed with exit status 1; Render retained the previous live revision.
- The current Render environment variable names are `DATABASE_URL`, `DEBUG`, `DEMO_MODE`, `ENVIRONMENT`, `LLM_PROVIDER`, `SECRET_KEY`, and `STORAGE_LOCAL_PATH`. `QDRANT_URL`, `QDRANT_API_KEY`, `CORS_ORIGINS`, and a Gemini API key variable are absent. Values were not opened or copied.
- The live workspace inventory shows no Render PostgreSQL resource; the external PostgreSQL provider, connection string, backups, version, schema, and records could not be identified or verified. No database or Qdrant provider credentials were available in the inspected Render variable names. No production data or backup was accessed.

## Repository repairs in this branch

- Removed demo seeding from `render.yaml` start command and set `DEMO_MODE=false`, `DEBUG=false`.
- Removed SQLite and mock LLM defaults from the production blueprint; existing provider values are `sync: false` and are not invented.
- Added required Qdrant, CORS, and LLM provider configuration slots.
- Set the Render blueprint health check to `/api/v1/health/ready`; add `/api/v1/health/live` for dependency-independent liveness. These routes exist in this branch only.
- Production startup now skips automatic table creation; schema changes require reviewed Alembic migrations. Production Qdrant initialization refuses to create a missing collection.
- Added a storage backend protocol around the existing local filesystem adapter. This is an integration seam, not a durable storage implementation; production persistence remains blocked until an approved persistent provider is configured.
- Production settings now reject demo/debug mode, SQLite, missing Qdrant credentials, localhost CORS, mock LLM, and document paths outside `/var/data/`.
- Production database and Qdrant outages no longer fall back to ephemeral SQLite or in-memory vectors. Detailed readiness returns 503 if dependencies are not healthy.

The changes are **not deployed**. The live Render variables remain unchanged. No database, vector collection, deployment, provider plan, or production data was changed.

## Release blockers

1. Identify the existing managed PostgreSQL provider and verify its URL, backups, schema, migration baseline, and data before configuring Render. No provider/resource was visible for this audit.
2. Identify and configure the existing Qdrant URL/key and inspect its collections before use; do not create or alter production collections without approval.
3. The current Free compute plan does not support persistent disks. Choose an already available durable storage provider or authorize the Render plan/cost required for a disk; no purchase was made.
4. Select a supported real LLM provider and configure its secret. Render currently has no Gemini key variable; do not use the mock provider in production.
5. Set `CORS_ORIGINS` to the approved Vercel production origin as a JSON array.
6. Reconcile the existing Render variables with the new fail-closed config before deploying; current production settings will intentionally fail startup until corrected.
7. Run synthetic production workflow tests only after PostgreSQL, Qdrant, storage, LLM, and CORS have been verified and an isolated test account/collection is approved.
