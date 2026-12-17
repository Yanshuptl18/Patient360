# Deployment Architecture

## Intended production topology

- **Frontend:** one canonical Vercel Hobby project at `https://patient360-omega.vercel.app/`, built from the React/Vite app in `frontend/`.
- **Backend API:** Render Free Web Service at `https://patient360-0uy1.onrender.com`.
- **Relational database:** Neon Free managed PostgreSQL (`sslmode=require`), configured with `DATABASE_URL`.
- **Vector database:** Weaviate Cloud Free (`Patient360Chunks` collection, 384-dim Cosine), configured with `WEAVIATE_URL`, `WEAVIATE_API_KEY`, and `WEAVIATE_COLLECTION_NAME`.
- **Document storage:** the zero-cost demo target (Render Free) has no persistent disk and uses ephemeral `/tmp/patient360_documents`. Uploaded PDFs are temporary; the curated synthetic PDFs in `demo_data/documents` are restored at startup. A Render persistent disk under `/var/data/` is optional only on paid plans.
- **Background work:** ingestion uses an in-process `ThreadPoolExecutor`; it is not durable across process restarts and no separate worker is currently configured.

Google Cloud is not an active, planned, or supported deployment target.

## Safe Render configuration

The checked-in `render.yaml` requires external provider credentials to be supplied in the Render Dashboard without committing secret values. Before deploying, configure:

1. Managed Neon PostgreSQL `DATABASE_URL` (must include `sslmode=require`).
2. Weaviate Cloud `WEAVIATE_URL`, `WEAVIATE_API_KEY`, and `WEAVIATE_COLLECTION_NAME=Patient360Chunks`.
3. `CORS_ORIGINS` set to `https://patient360-omega.vercel.app` (without wildcards or `*`).
4. `LLM_PROVIDER=gemini`, `GEMINI_MODEL=gemini-3.5-flash-lite`, and a valid free-tier `GEMINI_API_KEY`.
5. Zero-cost demo flags: `ENVIRONMENT=production`, `DEBUG=false`, `DEMO_MODE=false`, `DEMO_ACCOUNTS_ENABLED=true`, `ALLOW_DEV_FALLBACKS=false`, `STORAGE_MODE=ephemeral`, `STORAGE_LOCAL_PATH=/tmp/patient360_documents`, and `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`.
6. A strong production `SECRET_KEY` (`>= 32` characters, non-default).

The Render blueprint health check targets `/api/v1/health/ready`, which returns HTTP 503 when PostgreSQL, Weaviate, storage, ingestion queue, or the LLM provider is degraded. Production startup fails closed on invalid `SECRET_KEY`, `DEMO_MODE=true`, `DEBUG=true`, SQLite, missing Weaviate configuration, mock LLM, or wildcard/non-HTTPS `CORS_ORIGINS`.

The current Render service is on the Free plan and no persistent disk is configured. Adding one may require a paid plan. Do not deploy the updated blueprint until the existing database/vector provider, durable storage, CORS, LLM, and production variables are confirmed in Render. No secrets should be copied into Git or chat.

## Local development and validation

Use `.env.example` and Docker Compose only for development and tests. Synthetic fixtures and demo personas are not production accounts. Run the checks listed in [TEST_RESULTS.md](TEST_RESULTS.md) before proposing a deployment.
