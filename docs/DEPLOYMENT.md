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
- `STORAGE_MODE=ephemeral`, `STORAGE_LOCAL_PATH=/tmp/patient360_documents`, `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`

**Start command:** `alembic upgrade head && exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1`

**Health check:** `/api/v1/health/ready` returns `200` when DB, Weaviate, storage, Gemini, and job queue are ready (`503` if any fail).

## Known Free-Tier Limits

- **Temporary PDFs:** User uploads on `/tmp` clear when Render restarts. Sample PDFs in `demo_data/documents/` restore on startup. Paid Render disks use `STORAGE_MODE=persistent` under `/var/data/`.
- **No OCR on Render Free:** Native Python runtime has no `tesseract` (`ocr_tesseract_available: false`). Scanned-only PDFs are flagged for human review.

## Optional Docker Setup

`deployment/docker-compose.prod.yml` is a self-hosted blueprint (includes `tesseract-ocr`). It is checked in CI but **not** used by the live Render deployment. You must set `POSTGRES_PASSWORD`, `WEAVIATE_URL`, `WEAVIATE_API_KEY`, `SECRET_KEY`, and `GEMINI_API_KEY` before running it.

## Related Docs

- [ENV_VARS.md](ENV_VARS.md) — Every production variable
- [SECURITY.md](SECURITY.md) — Secret rules and JWT rotation
- [CONTRIBUTING.md](../CONTRIBUTING.md) — Local setup and checks
