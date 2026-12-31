# Deployment

Patient360 runs on free cloud tiers with no monthly hosting cost.

## Where Everything Runs

| Service | Platform | Key Detail |
| :--- | :--- | :--- |
| Frontend | Vercel Hobby | [patient360-omega.vercel.app](https://patient360-omega.vercel.app/) (`frontend/vercel.json` rewrites API calls to Render) |
| Backend | Render Free | [patient360-0uy1.onrender.com](https://patient360-0uy1.onrender.com) (`render.yaml`, 1 worker) |
| Database | Neon Free | Managed PostgreSQL (`sslmode=require`) |
| Vectors | Weaviate Cloud Free | `Patient360Chunks` (384-d Cosine, `BAAI/bge-small-en-v1.5`) |
| LLM | Google Gemini Free | `gemini-3.5-flash-lite` (Ollama and `mock` are blocked in production) |

## Render Setup (`render.yaml`)

Set these in the Render Dashboard (never commit real secrets). Full list: [ENV_VARS.md](ENV_VARS.md).

- `DATABASE_URL` — Neon PostgreSQL link with `sslmode=require`
- `WEAVIATE_URL`, `WEAVIATE_API_KEY`, `WEAVIATE_COLLECTION_NAME=Patient360Chunks`
- `CORS_ORIGINS=https://patient360-omega.vercel.app` (no `*` wildcard)
- `LLM_PROVIDER=gemini`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `GEMINI_API_KEY`
- `SECRET_KEY` (32+ random chars) and `METRICS_AUTH_TOKEN`
- `ENVIRONMENT=production`, `DEBUG=false`, `DEMO_MODE=false`, `DEMO_ACCOUNTS_ENABLED=true`
- `STORAGE_MODE=ephemeral`, `STORAGE_LOCAL_PATH=/tmp/patient360_documents`, `EPHEMERAL_STORAGE_ACKNOWLEDGED=true` (or switch to durable S3-compatible storage — see below)

**Start command:** `alembic upgrade head && exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1`

**Health check:** `/api/v1/health/ready` returns `200` when core services are ready (`503` if any fail) and reports `availability` (`available`, `degraded`, `unavailable`, or `not_configured`) for `api`, `database`, `vector_store`, `storage`, `ocr`, `llm_provider`, and `ingestion_queue`.

## Durable Object Storage (Free-Tier Option: Cloudflare R2)

The backend supports provider-independent S3-compatible object storage (`ObjectStorageProvider`, AWS SigV4 over `httpx` with no heavy SDK dependency). To replace ephemeral `/tmp` storage with durable storage on Render Free:

```text
STORAGE_MODE=object_storage
OBJECT_STORAGE_PROVIDER=r2
OBJECT_STORAGE_ENDPOINT=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
OBJECT_STORAGE_BUCKET=<your-bucket-name>
OBJECT_STORAGE_REGION=auto
OBJECT_STORAGE_ACCESS_KEY_ID=<your-r2-access-key-id>
OBJECT_STORAGE_SECRET_ACCESS_KEY=<your-r2-secret-access-key>
OBJECT_STORAGE_PREFIX=documents
```

When `STORAGE_MODE=object_storage` is set, the backend **never** falls back silently to `/tmp`; missing or unreachable credentials fail startup/readiness clearly.

## Known Free-Tier Limits

- **Temporary PDFs (until `OBJECT_STORAGE_*` is configured):** User uploads on `/tmp` clear when Render restarts and `storage.availability` honestly reports `degraded`. Sample PDFs in `demo_data/documents/` restore on startup.
- **No OCR on Render Free native Python runtime:** `render.yaml` uses `runtime: python`, which has no `tesseract` binary (`ocr.availability: "unavailable"`). Scanned image-only PDFs are rejected/flagged rather than falsely reported as extracted. Use `deployment/docker/backend.Dockerfile` (which installs `tesseract-ocr` + `tesseract-ocr-eng` and sets `TESSERACT_CMD=/usr/bin/tesseract`) to enable OCR in deployment.
- **Cold starts:** Free-tier backends spin down after idle periods. Startup uses bounded exponential backoff for PostgreSQL connections (`DB_CONNECT_MAX_RETRIES`, `DB_CONNECT_RETRY_BASE_SECONDS`). No artificial keep-alive traffic is used.

## Optional Docker Setup

`deployment/docker-compose.prod.yml` is a self-hosted blueprint (includes `tesseract-ocr`). It is checked in CI but **not** used by the live Render deployment. You must set `POSTGRES_PASSWORD`, `WEAVIATE_URL`, `WEAVIATE_API_KEY`, `SECRET_KEY`, and `GEMINI_API_KEY` before running it.

## Related Docs

- [ENV_VARS.md](ENV_VARS.md) — Every production variable
- [SECURITY.md](SECURITY.md) — Secret rules and JWT rotation
- [CONTRIBUTING.md](../CONTRIBUTING.md) — Local setup and checks
