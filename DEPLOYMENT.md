# Deployment Architecture

## Active Production Topology (Zero-Cost Portfolio Deployment)

Patient360 runs on the following free-tier hosting architecture:

- **Frontend:** Vercel Hobby at [https://patient360-omega.vercel.app/](https://patient360-omega.vercel.app/) (root directory `frontend/`, configuration in `frontend/vercel.json` rewriting `/api/*`, `/health*`, `/docs`, and `/openapi.json` to Render).
- **Backend API:** Render Free Web Service at [https://patient360-0uy1.onrender.com](https://patient360-0uy1.onrender.com) (`render.yaml`, single `uvicorn` worker).
- **Relational database:** Neon Free managed PostgreSQL (`sslmode=require`), configured via `DATABASE_URL`.
- **Vector database:** Weaviate Cloud Free (`Patient360Chunks` collection, 384-dim Cosine, `BAAI/bge-small-en-v1.5`), configured via `WEAVIATE_URL`, `WEAVIATE_API_KEY`, and `WEAVIATE_COLLECTION_NAME`.
- **LLM provider:** Google Gemini free tier (`LLM_PROVIDER=gemini`, `GEMINI_MODEL=gemini-3.5-flash-lite`) authenticated via `GEMINI_API_KEY`. Mock LLM and local Ollama are disabled in production.
- **Document storage:** Render Free has no persistent disk and uses ephemeral `/tmp/patient360_documents` (`STORAGE_MODE=ephemeral`, `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`). User-uploaded PDFs do not survive container restarts, whereas Neon records, Weaviate vectors, and the 10 curated synthetic PDFs in `demo_data/documents/` (restored on startup by `restore_demo_assets()`) persist. A Render persistent disk mounted under `/var/data/` is only supported on paid plans (`STORAGE_MODE=persistent`).
- **OCR capability:** Render's native Python runtime does not include system `tesseract` (`ocr_tesseract_available: false` at `/health/release`). Scanned image-only PDFs safely return empty text with `requires_human_verification=true`. Container builds (`deployment/docker/backend.Dockerfile`) install `tesseract-ocr`.
- **Background work:** Ingestion runs in-process via `ThreadPoolExecutor` with lease recovery; there is no separate worker queue service.

## Render Configuration (`render.yaml`)

Required Render Dashboard secrets and environment values (never commit secret values to Git; see [PRODUCTION_ENVIRONMENT_VARIABLES.md](PRODUCTION_ENVIRONMENT_VARIABLES.md)):

1. Managed Neon PostgreSQL `DATABASE_URL` (must include `sslmode=require`).
2. Weaviate Cloud `WEAVIATE_URL`, `WEAVIATE_API_KEY`, and `WEAVIATE_COLLECTION_NAME=Patient360Chunks`.
3. `CORS_ORIGINS=https://patient360-omega.vercel.app` (explicit HTTPS origin, no wildcards) and optional anchored `CORS_ORIGIN_REGEX`.
4. `LLM_PROVIDER=gemini`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `GEMINI_API_KEY`, `ALLOW_MOCK_IN_PRODUCTION=false`, `LLM_FALLBACK_TO_MOCK=false`.
5. Portfolio demo flags: `ENVIRONMENT=production`, `DEBUG=false`, `DEMO_MODE=false`, `DEMO_ACCOUNTS_ENABLED=true`, `ALLOW_DEV_FALLBACKS=false`, `STORAGE_MODE=ephemeral`, `STORAGE_LOCAL_PATH=/tmp/patient360_documents`, `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`.
6. Cryptographic `SECRET_KEY` (>= 32 random characters, non-default) and `METRICS_AUTH_TOKEN`.

Startup runs `alembic upgrade head && exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1`, and Render checks `/api/v1/health/ready` (HTTP 200 when PostgreSQL, Weaviate, writable storage, Gemini, and the ingestion queue are all healthy; HTTP 503 otherwise).

## Alternative Self-Hosted Docker Compose Blueprint (Not Used by Live Production)

The repository also includes `deployment/docker-compose.prod.yml` and Dockerfiles in `deployment/docker/` as a self-hosted container blueprint (syntax-validated in CI via `docker compose -f deployment/docker-compose.prod.yml config --quiet`, not deployed as the active production host). Before running it locally, you must provide `POSTGRES_PASSWORD`, `WEAVIATE_URL`, `WEAVIATE_API_KEY`, `SECRET_KEY`, and `GEMINI_API_KEY` in the environment. Note also that `deployment/docker/backend.Dockerfile` sets `ENVIRONMENT=production` without copying `demo_data/`.

## Local Development and Verification

- Use `.env.example` and `deployment/docker-compose.yml` (PostgreSQL 16 + Weaviate 1.24.0) for local development.
- SQLite (`ALLOW_DEV_FALLBACKS=true`) and `LLM_PROVIDER=mock` are strictly for local development and automated testing; production startup rejects them.
- See [CONTRIBUTING.md](CONTRIBUTING.md) for the full verification command checklist and [SECRETS_AND_KEY_ROTATION.md](docs/security/SECRETS_AND_KEY_ROTATION.md) for key rotation procedures.
