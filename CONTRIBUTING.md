# Contributing

## Development Setup

1. Create a Python 3.11+ virtual environment and install `requirements.txt`.
2. Install frontend dependencies from `frontend/` using Node.js 20 with `npm ci`.
3. Copy `.env.example` to `.env` for local development.
   - Recommended infrastructure: start local PostgreSQL 16 and Weaviate 1.24.0 with `docker compose -f deployment/docker-compose.yml up -d`, run `alembic upgrade head`, and seed synthetic cohorts with `python scripts/seed_demo_data.py`.
   - Offline fallback without Docker: set `ALLOW_DEV_FALLBACKS=true` and `DATABASE_URL=sqlite:///./patient360_dev.db` in `.env`, then run `python scripts/seed_demo_data.py --skip-vectors`.
4. Demo personas (`DEMO_MODE` / `DEMO_ACCOUNTS_ENABLED`) and `LLM_PROVIDER=mock` use strictly synthetic data and must never be used with real patient records.

## Verification Checks

Run before submitting a pull request:

```powershell
ruff check .
mypy backend
pytest -vv --tb=short
cd frontend
npm ci
npm run type-check
npm run test
npm run build
cd ..
docker compose -f deployment/docker-compose.yml config --quiet
git diff --check
```

GitHub Actions (`.github/workflows/ci.yml`) runs Ruff, MyPy, offline pytest (`ENVIRONMENT=testing`, `LLM_PROVIDER=mock`), frontend TypeScript/Vitest/Vite build, `frontend/vercel.json` JSON validation, and `docker compose -f deployment/docker-compose.prod.yml config --quiet` on pushes and pull requests to `main`/`master`.

## Production Configuration & Safety

Do not commit `.env`, API keys, tokens, or real patient records. Production credentials are managed in the Render and Vercel dashboards (`ENVIRONMENT=production`, Neon PostgreSQL with `sslmode=require`, Weaviate Cloud `Patient360Chunks`, `CORS_ORIGINS=https://patient360-omega.vercel.app`, Gemini `gemini-3.5-flash-lite`, and Render Free ephemeral `/tmp/patient360_documents` storage with startup restoration of curated synthetic PDFs). See [DEPLOYMENT.md](DEPLOYMENT.md) and [PRODUCTION_ENVIRONMENT_VARIABLES.md](PRODUCTION_ENVIRONMENT_VARIABLES.md).
