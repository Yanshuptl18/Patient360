# Deployment Architecture

## Intended production topology

- **Frontend:** one canonical Vercel project, built from the React/Vite app in `frontend/`.
- **Backend API:** Render at `https://patient360-backend.onrender.com`.
- **Relational database:** the existing managed PostgreSQL provider, configured with `DATABASE_URL`.
- **Vector database:** the existing Qdrant provider, configured with `QDRANT_URL`, `QDRANT_API_KEY`, and `QDRANT_COLLECTION_NAME`.
- **Document storage:** the zero-cost demo target (Render Free) has no persistent disk and uses ephemeral `/tmp/patient360_documents`. Uploaded PDFs are temporary; the curated synthetic PDFs in `demo_data/documents` are restored at startup. A Render persistent disk under `/var/data/` is optional only on paid plans.
- **Background work:** ingestion uses an in-process `ThreadPoolExecutor`; it is not durable across process restarts and no separate worker is currently configured.

Google Cloud is not an active, planned, or supported deployment target.

## Verified live state

Two Vercel projects are connected to `Yanshuptl18/Patient360`, both deploy `main`, and both have Production aliases. The repository-documented canonical candidate is `frontend` at `https://frontend-roan-two-11.vercel.app`. The second project `patient360` at `https://patient360-smoky.vercel.app` remains intact; no project, alias, or production automation was changed. See [the Vercel audit](VERCEL_PROJECT_AUDIT.md).

The current Render service is **not production-ready**. Its detailed health endpoint reports SQLite, an embedded Qdrant substitute with zero vectors, local document storage under the build directory, and a mock LLM. Its latest deploy of `c5a9724` failed. The current live configuration has not been changed. See [the Render audit](RENDER_PRODUCTION_AUDIT.md).

## Safe Render configuration

The checked-in `render.yaml` no longer seeds demo data or supplies SQLite/mock values. It requires the existing provider configuration to be supplied by the Render account without committing secret values. Before using it, configure:

1. The existing managed PostgreSQL `DATABASE_URL`.
2. The existing Qdrant URL and API key.
3. An approved `CORS_ORIGINS` JSON array containing the official production Vercel origin.
4. A supported real `LLM_PROVIDER` and its provider credential.
5. For the ₹0/month demo: no disk. Keep `STORAGE_MODE=ephemeral`, `STORAGE_LOCAL_PATH=/tmp/patient360_documents` and `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`. Only if a paid disk is ever approved, mount it under `/var/data/` and switch to persistent mode.
6. A strong production `SECRET_KEY` (Render-generated in the blueprint).

The blueprint health check uses `/api/v1/health`. Detailed readiness now returns HTTP 503 when any required component is degraded. Production startup rejects demo mode, debug mode, SQLite, missing Qdrant configuration, mock LLM, and localhost CORS origins. When `STORAGE_MODE=persistent` it also requires the `/var/data` disk mount; the zero-cost demo instead uses explicitly acknowledged ephemeral storage (`EPHEMERAL_STORAGE_ACKNOWLEDGED=true`) and is reported as non-durable by the readiness probe. Production database and Qdrant connection failures do not fall back to ephemeral services.

The current Render service is on the Free plan and no persistent disk is configured. Adding one may require a paid plan. Do not deploy the updated blueprint until the existing database/vector provider, durable storage, CORS, LLM, and production variables are confirmed in Render. No secrets should be copied into Git or chat.

## Local development and validation

Use `.env.example` and Docker Compose only for development and tests. Synthetic fixtures and demo personas are not production accounts. Run the checks listed in [TEST_RESULTS.md](TEST_RESULTS.md) before proposing a deployment.
