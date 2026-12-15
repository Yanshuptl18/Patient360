# Production Deployment Report

**Updated:** 2026-12-15
**Status:** **NOT DEPLOYED** — deployment is blocked by unsafe live Render dependencies and unapproved Vercel domain/project consolidation.

## GitHub

- PR #1 is merged into `main` at `c5a972433905113bd3397158fd06881c1d3cdb29`.
- PR #2 is open: [chore: audit and consolidate Patient360 production architecture](https://github.com/Yanshuptl18/Patient360/pull/2), base `main`, head `codex/patient360-single-production` at `b32822e` before the current repairs are committed.
- Vercel statuses on PR #2 reported Ready for both `frontend` and `patient360` previews.
- GitHub combined commit status showed both Vercel contexts passing. The GitHub connector returned no GitHub Actions workflow run for the PR head when checked; this must be rechecked after pushing the current repair commit.
- No main branch update or merge was performed.

## Hosting state

| Item | Verified state |
|---|---|
| Canonical Vercel candidate | `frontend` project; current documented alias `https://frontend-roan-two-11.vercel.app` |
| Duplicate Vercel production project | `patient360`; alias `https://patient360-smoky.vercel.app` |
| Active production Vercel aliases | 2, both Ready from merged commit `c5a9724` on `main` |
| PR previews | Both projects produced Ready previews for PR #2 |
| Render backend | One `patient360-backend` service on branch `main`; previous revision live, latest deploy of `c5a9724` failed |
| Database | **FAIL** — live health reports SQLite, not managed PostgreSQL |
| Vector DB | **FAIL** — embedded Qdrant substitute with 0 vectors; logs show connection refused |
| Document storage | **FAIL** — local Render project directory; persistent disk absent |
| LLM | **FAIL** — mock provider reported online |
| Worker | **BLOCKED** — in-process thread pool only; no durable worker/queue |

## Test and deployment state

- Local backend, frontend, lint, type checks, build, and Compose config results are recorded in `TEST_RESULTS.md`.
- Production health/readiness is **FAIL**: `/health` liveness responds, `/health/ready` is 404, and detailed health falsely reports unsafe dependencies as healthy.
- Production authentication, uploads/OCR, retrieval/RAG, data isolation, and persistence are **NOT TESTED**; no synthetic production data was created.
- Current branch code and `render.yaml` repairs have not been deployed. No provider variables, plans, domains, databases, Qdrant collections, or production data were changed.

## Before deployment

1. Configure existing PostgreSQL, Qdrant, an approved Vercel CORS origin, a real LLM provider, and durable `/var/data/` storage in Render.
2. Decide whether `patient360-smoky.vercel.app` can be retired or its production automation paused; the alias remains public until confirmed.
3. Verify updated code and provider configuration in CI, then run synthetic production smoke tests.

No production deployment is claimed by this report.
