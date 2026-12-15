# Contributing

## Development setup

1. Create a Python 3.11 virtual environment and install `requirements.txt`.
2. Install frontend dependencies from `frontend/` with `npm ci`.
3. Use `.env.example` and Docker Compose for local development only. Demo personas and mock LLM are for development/tests; do not use them with production data.

## Checks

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
docker compose -f deployment/docker-compose.prod.yml config --quiet
git diff --check
```

GitHub Actions runs the backend lint/type checks, backend suite, frontend build, and Compose validation on pushes and pull requests to `main`/`master`. Vercel creates preview deployments for pull requests.

## Production configuration

Do not commit secrets or real patient records. Production values are configured in the hosting provider, not in `.env.example` or Git. Production startup requires managed PostgreSQL, authenticated external Qdrant, an approved frontend CORS origin, a real LLM provider, and durable document storage. See [DEPLOYMENT.md](DEPLOYMENT.md).
