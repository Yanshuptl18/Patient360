# Deployment Architecture

## Intended production topology

- **Frontend:** one canonical Vercel project, built from the React/Vite app in `frontend/` and served as a single Patient360 application.
- **Backend API:** Render, currently documented as `https://patient360-backend.onrender.com`.
- **Relational data:** the existing managed PostgreSQL provider, configured on the backend with `DATABASE_URL`.
- **Vector search:** the existing Qdrant provider, configured with `QDRANT_URL`, `QDRANT_API_KEY`, and `QDRANT_COLLECTION_NAME`.
- **Document storage:** must be a durable production storage service. The code currently uses `STORAGE_LOCAL_PATH`; local filesystem persistence on Render is not verified and must not be assumed durable.

The Render worker is not a separate deployment requirement in the current code: ingestion jobs run through an in-process `ThreadPoolExecutor` in the web service. This means jobs are not durable across process restarts. Do not represent a separate worker as operational unless a worker service and shared queue are actually configured.

## Repository configuration and live status

The repository has two Vercel configurations (`vercel.json` at the repository root and `frontend/vercel.json` for a frontend-root project). They both build the same frontend and point at the same documented Render URL. They correspond to plausible project roots, but this checkout does not prove which Vercel project owns the production domain. Do not remove either configuration or identify a canonical project until the Vercel account's domains, deployments, and project settings are inspected.

The checked-in `render.yaml` is **not production-safe as currently written**: it seeds demo data, enables `DEMO_MODE`, configures SQLite and a mock LLM, and does not declare Qdrant credentials or durable document storage. These values conflict with this document's intended production topology. The actual Render account could differ from the blueprint; its settings could not be inspected because provider access was unavailable. Treat the blueprint as blocked pending a safe reconciliation with the live service configuration and required secret values.

Both Vercel configurations route the SPA and selected API paths to the documented Render hostname. Live frontend-to-backend routing, service health, database and Qdrant connectivity, production environment variables, and domain ownership remain unverified. See the audit reports in this repository.

## Local development

Use the local `.env.example`, Docker Compose, and development settings for local work. Never use demo credentials or synthetic fixtures with production data. Google Cloud is excluded from the supported and intended deployment architecture.
