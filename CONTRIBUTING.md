# Contributing

Thanks for checking out Patient360. Keep changes small, clean, and tested.

## Setup

1. Create a Python `3.11+` venv and run `pip install -r requirements.txt`.
2. In `frontend/`, run `npm ci` with Node.js `20`.
3. Copy `.env.example` to `.env`.
   - **With Docker:** `docker compose -f deployment/docker-compose.yml up -d`, `alembic upgrade head`, then `python scripts/seed_demo_data.py`.
   - **Without Docker:** set `ALLOW_DEV_FALLBACKS=true`, `DATABASE_URL=sqlite:///./patient360_dev.db`, and `LLM_PROVIDER=mock`, then run `python scripts/seed_demo_data.py --skip-vectors`.

## Before You Push

```powershell
ruff check .
mypy backend
pytest -vv --tb=short

cd frontend
npm run type-check
npm run test
npm run build
cd ..

docker compose -f deployment/docker-compose.yml config --quiet
git diff --check
```

GitHub Actions (`.github/workflows/ci.yml`) runs these checks on pushes and pull requests to `main`.

## Safety Rules

- Never commit `.env`, passwords, API keys, or tokens.
- Use fake (synthetic) patient data only.
- Production settings live in Render and Vercel — see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) and [docs/ENV_VARS.md](docs/ENV_VARS.md).
