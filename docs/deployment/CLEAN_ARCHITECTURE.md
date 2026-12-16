# Patient360 Clean Production & PR-Preview Architecture

## Topology Overview

Patient360 runs on a minimal, free-tier compatible single-frontend + single-backend architecture:

1. **Frontend (ONE Vercel Project):**
   - Root Directory: `frontend/`
   - Configuration: `frontend/vercel.json`
   - Production Branch: `main`
   - GitHub PR Previews: Enabled automatically by Vercel; `/api/*` rewrites proxy API traffic to the Render backend URL, and `CORS_ORIGIN_REGEX` allows explicit HTTPS preview subdomains (`^https://patient360-.*\.vercel\.app$`).

2. **Backend (ONE Render Web Service):**
   - Service: `patient360-backend` (`render.yaml`, `plan: free`)
   - Startup: `alembic upgrade head && exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1`
   - Ingestion executes in-process without requiring a separate worker service.

3. **Data & AI Dependencies:**
   - **PostgreSQL 16:** Managed PostgreSQL instance configured via `DATABASE_URL`.
   - **Qdrant:** Managed Qdrant Cloud cluster (`QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION_NAME=patient360_chunks`).
   - **LLM Provider:** Google Gemini (`gemini-2.5-flash-lite`) via `x-goog-api-key` header; mock fallback is disabled in production.

## Storage Strategy by Render Plan

| Render Plan | `STORAGE_MODE` | `STORAGE_LOCAL_PATH` | Behavior |
| :--- | :--- | :--- | :--- |
| **Free** | `ephemeral` | `/tmp/patient360_documents` | PDFs are parsed immediately into PostgreSQL chunks and Qdrant vectors; `/tmp` is writable on startup without a paid disk mount. |
| **Starter+** | `persistent` | `/var/data/documents` | Enforces attached Render persistent disk mount under `/var/data/` for raw PDF retention across restarts. |
