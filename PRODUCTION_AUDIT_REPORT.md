# Production Audit Report

**Updated:** 2026-12-15. This replaces earlier provider/configuration statements that no longer match the merged `main` checkout.

## Intended architecture

One Patient360 application: Vercel frontend → Render API → existing managed PostgreSQL and Qdrant. Google Cloud is not a deployment target.

## Findings

- GitHub PR #1 is merged. Merge commit: `c5a972433905113bd3397158fd06881c1d3cdb29`.
- The repo contains root and `frontend/` Vercel configs that both build the same app and target the documented Render hostname. Which Vercel project/domain is canonical cannot be established from local files.
- Current `render.yaml` is inconsistent with the intended production design: demo seed command and mode enabled, SQLite database URL, mock LLM allowed in production, no explicit health check, no Qdrant config, no durable document storage, no worker definition.
- Actual Vercel projects, Render settings, environment variable names, production database/Qdrant state, and active deployment counts are **BLOCKED** by provider access.
- Public fetches for the documented Vercel and Render endpoints were inaccessible through the available fetch tool. This is not evidence the services are down or healthy.
- No production deployment, provider change, domain change, database access, or Qdrant mutation occurred.

## Verification

Local checks passed: Ruff, MyPy, 195 backend tests, frontend type-check, 21 frontend tests, Vite build, Docker Compose config parse, and diff check at execution time. See `TEST_RESULTS.md` for details and limitations.

Production workflows, database/Qdrant connectivity, effective CORS, secrets, live account isolation, persistent storage, and performance are not verified. The Render blueprint finding should be resolved against the actual service before a deployment release.

## Security status

- **FAIL (checked-in production blueprint):** demo data seeding and demo mode enabled; mock LLM explicitly allowed. Default CORS configuration in the backend is localhost-only unless overridden.
- **PASS (local code/test evidence):** upload type/size/path validation and user/patient isolation have passing automated tests. Frontend API requests use same-origin relative paths by default and contain no checked-in API credential field.
- **BLOCKED:** effective production CORS, JWT secret, provider credentials, frontend artifact scan, debug state, account permissions, and production patient isolation could not be audited without provider access.
- No secret values were printed. `.env` is not tracked by Git; only `.env.example` is tracked.

Detailed evidence: `SINGLE_PRODUCTION_ARCHITECTURE.md`, `VERCEL_PROJECT_AUDIT.md`, `RENDER_PRODUCTION_AUDIT.md`, `PRODUCTION_SMOKE_TEST_REPORT.md`, and `PRODUCTION_DEPLOYMENT_REPORT.md`.
