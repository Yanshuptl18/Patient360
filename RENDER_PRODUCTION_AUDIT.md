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
| Start command | `python scripts/seed_demo_data.py && uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1` | **FAIL** — runs demo seeding before serving |
| Health check | No explicit Render health path in current service settings | **FAIL** — repository docs previously mentioned a nonexistent `/health/ready` route |
| Environment variable names | `DATABASE_URL`, `DEBUG`, `DEMO_MODE`, `ENVIRONMENT`, `LLM_PROVIDER`, `SECRET_KEY`, `STORAGE_LOCAL_PATH` | Names inspected; secret values were not exposed |
| Qdrant/CORS variables | No `QDRANT_URL`, `QDRANT_API_KEY`, or `CORS_ORIGINS` shown | **FAIL** |
| Worker | No separate worker service found; jobs use in-process thread pool | **BLOCKED** for durable processing |
| Persistent storage | No persistent disk shown; service is on Free plan | **FAIL** — local storage is not durable |

## Live endpoint and logs

- `GET /health` returns `{"status":"OK","version":"0.1.0"}`.
- `GET /health/ready` returns `404`.
- `GET /api/v1/health` reports `status: HEALTHY`, but also reports SQLite as the database, an embedded Qdrant substitute with **0 vectors**, writable files under `/opt/render/project/src/storage/documents`, and a mock LLM. Treat the health status as a false positive; those components do not satisfy the production architecture.
- Render application logs show Qdrant connection refused and fallback to in-memory embedded vectors.
- The service dashboard displayed live revision `9862725`. The latest deployment of merged commit `c5a9724` failed with exit status 1; Render retained the previous live revision.
- PostgreSQL, Qdrant authentication, CORS, LLM provider credentials, and production data were not accessed. No secret values were revealed.

## Repository repairs in this branch

- Removed demo seeding from `render.yaml` start command and set `DEMO_MODE=false`, `DEBUG=false`.
- Removed SQLite and mock LLM defaults from the production blueprint; existing provider values are `sync: false` and are not invented.
- Added required Qdrant, CORS, and LLM provider configuration slots.
- Set Render health check to `/api/v1/health`.
- Production settings now reject demo/debug mode, SQLite, missing Qdrant credentials, localhost CORS, mock LLM, and document paths outside `/var/data/`.
- Production database and Qdrant outages no longer fall back to ephemeral SQLite or in-memory vectors. Detailed readiness returns 503 if dependencies are not healthy.

The changes are **not deployed**. The live Render variables remain unchanged. No database, vector collection, deployment, provider plan, or production data was changed.

## Release blockers

1. Configure the existing managed PostgreSQL URL and existing Qdrant URL/key in Render.
2. Attach durable storage under `/var/data/` and set `STORAGE_LOCAL_PATH`; no disk is currently configured and the Free plan may not support it.
3. Select a supported real LLM provider and configure its secret.
4. Set `CORS_ORIGINS` to the official Vercel production origin as a JSON array.
5. Reconcile the existing Render variables with the new fail-closed config before deploying; current production settings will intentionally fail startup until corrected.
6. Run synthetic production workflow tests only after PostgreSQL, Qdrant, storage, LLM, and CORS have been verified.
