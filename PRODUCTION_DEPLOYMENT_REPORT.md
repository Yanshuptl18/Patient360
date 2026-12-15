# Production Deployment Report

**Updated:** 2026-12-15
**Status:** **NOT DEPLOYED** — deployment is blocked by unsafe live Render dependencies and unapproved Vercel domain/project consolidation.

## GitHub

- PR #1 is merged into `main` at `c5a972433905113bd3397158fd06881c1d3cdb29`.
- PR #2 is open: [chore: audit and consolidate Patient360 production architecture](https://github.com/Yanshuptl18/Patient360/pull/2), base `main`, head `codex/patient360-single-production` at `f5f9e2d` (repair commit pushed).
- Latest previously inspected checks: GitHub Actions run #28 completed successfully (all four jobs); Vercel previews for both projects reported Ready. A later check in the current task recorded run #30 with all four GitHub Actions jobs and 7/7 PR checks successful before the Phase 3 code changes. The new changes still need a fresh CI run.
- No main branch update or merge was performed.

## Hosting state

| Item | Verified state |
|---|---|
| Canonical Vercel candidate | `frontend` project; current documented alias `https://frontend-roan-two-11.vercel.app` |
| Duplicate Vercel production project | `patient360`; alias `https://patient360-smoky.vercel.app` |
| Active production Vercel aliases | 2, both Ready from merged commit `c5a9724` on `main` |
| PR previews | Both projects produced Ready previews for PR #2 |
| Render backend | One `patient360-backend` service on branch `main`; revision `9862725` remains live; latest deploy of `c5a9724` failed after 1m58s. Live start command still runs demo seeding. |
| Database | **FAIL** — live health reports SQLite, not managed PostgreSQL |
| Vector DB | **FAIL** — embedded Qdrant substitute with 0 vectors; logs show connection refused |
| Document storage | **FAIL** — local Render project directory; persistent disk absent |
| LLM | **FAIL** — mock provider reported online |
| Worker | **BLOCKED** — in-process thread pool only; no durable worker/queue |

## Test and deployment state

- Local backend, frontend, lint, type checks, build, and Compose config results are recorded in `TEST_RESULTS.md`.
- Production health/readiness is **FAIL**: `/health` liveness responds, `/api/v1/health/ready` is 404, and `/api/v1/health` falsely reports SQLite, embedded Qdrant (0 vectors), ephemeral local storage, and mock LLM as healthy. The branch's new readiness and liveness routes are not deployed.
- Production authentication, uploads/OCR, retrieval/RAG, data isolation, and persistence are **NOT TESTED**; no synthetic production data was created.
- Current branch code and `render.yaml` repairs have not been deployed. No provider variables, plans, domains, databases, Qdrant collections, or production data were changed.

The live Render Free plan explicitly does not support persistent disks. No PostgreSQL resource was visible in the Render workspace; the existing external provider, backups, and database baseline remain unidentified. The inspected environment variable names omit Qdrant URL/key, CORS origins, and Gemini API credentials (secret values were not inspected). The branch adds a storage interface but does not implement or provision durable storage. Vercel has two active production projects/aliases; `frontend` remains the proposed canonical project, but the single official production URL has not been established account-wide. Neither project was retired or modified.

## Before deployment

1. Configure existing PostgreSQL, Qdrant, an approved Vercel CORS origin, a real LLM provider, and durable `/var/data/` storage in Render.
2. Decide whether `patient360-smoky.vercel.app` can be retired or its production automation paused; the alias remains public until confirmed.
3. Verify updated code and provider configuration in CI, then run synthetic production smoke tests.

No production deployment is claimed by this report.
