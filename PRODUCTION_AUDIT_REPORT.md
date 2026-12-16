# Production Audit Report

**Updated:** 2026-12-15

## Intended architecture

One Patient360 application: one Vercel frontend → Render API → existing managed PostgreSQL and Qdrant. Google Cloud is excluded.

## Findings

- PR #1 is merged into `main` at `c5a972433905113bd3397158fd06881c1d3cdb29`.
- Two Vercel projects, `frontend` and `patient360`, are linked to the same repository, deploy `main`, and produce Ready PR previews. Their production aliases are `frontend-roan-two-11.vercel.app` and `patient360-smoky.vercel.app`; both are Vercel-owned aliases and no custom domains were listed.
- `frontend-roan-two-11.vercel.app` is the URL currently documented by the repository. The `patient360` production alias remains active; it was not removed or redirected.
- The live Render service runs a demo seeder before startup. Its detailed health endpoint reports SQLite, embedded Qdrant with zero vectors, local non-durable storage, and a mock LLM while returning `HEALTHY`. `/health/ready` is 404. The latest deployment of `c5a9724` failed and the previous revision remains live.
- Render variables show `DATABASE_URL`, `DEBUG`, `DEMO_MODE`, `ENVIRONMENT`, `LLM_PROVIDER`, `SECRET_KEY`, and `STORAGE_LOCAL_PATH`. No Qdrant/CORS variable names are present. Secret values were not revealed.
- Production guard fixes and a safe `render.yaml` were added locally; they have not been deployed. No provider settings or data were changed.

## Security status

- **FAIL (live service):** demo seeding/mode, SQLite, in-memory Qdrant fallback, ephemeral local storage, and mock LLM.
- **PASS (branch code):** production config now fails closed on demo/debug, SQLite, missing Qdrant auth, localhost CORS, mock LLM, and storage outside `/var/data/`; DB/Qdrant connection failures do not silently substitute ephemeral stores; readiness returns 503 unless dependencies are healthy.
- **PASS (local test evidence):** existing suites cover authentication/token expiry, patient/document isolation, upload validation, retrieval/RAG/citations, OCR, and security using synthetic fixtures.
- **BLOCKED:** production auth/isolation, provider credentials and connectivity, durable storage, CORS, LLM, and end-to-end persistence cannot be verified against current service configuration.

## Local verification

See `TEST_RESULTS.md` for the final test run on this branch. Vercel frontend-to-backend liveness is verified only through the `patient360` project's `/health` rewrite; the documented `frontend` alias currently falls back to the SPA for `/health`.

## Remaining release blockers

1. Configure existing PostgreSQL and Qdrant values in Render, without exposing them.
2. Attach durable storage under `/var/data/`; the current Free service has no disk.
3. Set a real LLM provider/credential and approved Vercel CORS origin.
4. Approve the handling of the duplicate Vercel alias before changing its domain or production automation.
5. After configuration, rerun CI and synthetic production end-to-end workflows. No deployment is verified.
