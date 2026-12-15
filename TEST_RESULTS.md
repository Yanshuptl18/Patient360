# Test Results

**Run date:** 2026-12-15
**Revision:** working tree based on `d052a84` on `codex/patient360-single-production` (Phase 3 fixes are uncommitted in this report)

## Local checks

| Check | Result | Details |
|---|---|---|
| `ruff check .` | **PASS** | All checks passed on the repair branch. |
| `mypy backend` | **PASS** | No issues in 97 source files. |
| `pytest -vv --tb=short` | **PASS** | 211 passed, 0 failed, 0 skipped/errors. One Starlette/AnyIO deprecation warning. Run with `.venv` Python outside the Windows sandbox because the first loopback integration test stalls inside it. |
| `npm run type-check` | **PASS** | TypeScript completed successfully. |
| `npm run test` | **PASS** | 7 files, 21 tests passed. |
| `npm run build` | **PASS** | Vite production bundle built successfully. |
| `docker compose -f deployment/docker-compose.prod.yml config --quiet` | **PASS WITH WARNINGS** | Parsed successfully. Unset local `SECRET_KEY` and `GEMINI_API_KEY` defaulted blank; Compose also noted obsolete `version`. No values were printed. |
| Render blueprint YAML parse | **PASS** | `render.yaml` parses; it requires production provider settings, removes demo seeding, and targets `/api/v1/health/ready`. |
| `git diff --check` | **PASS** | No whitespace errors at the last check; rerun after final documentation edits. |
| Production safety guards | **PASS (local code)** | Reject unsafe demo/debug, SQLite, missing Qdrant credentials, non-explicit CORS origins, mock LLM, and unsafe persistent paths; production DB/Qdrant failures do not fall back; readiness returns 503 when checks fail; production does not auto-create schema or Qdrant collections. |
| Live Render production readiness | **FAIL** | Current service still reports SQLite, embedded Qdrant with 0 vectors, local non-durable storage, and mock LLM. `/api/v1/health/ready` returns 404. Live start command runs demo seeding. Latest deploy failed; no changes deployed. |
| Vercel project consolidation | **BLOCKED** | Two projects currently create production aliases/checks. `frontend` is the proposed canonical project; no alias or provider automation was changed. |
| PostgreSQL/Qdrant live connectivity | **FAIL** | Render health reports SQLite and embedded Qdrant; provider connectivity is not established. |
| Production end-to-end workflows | **NOT TESTED** | No production accounts/documents were created. Live auth, upload/OCR, ingestion, retrieval, citations, persistence, and user isolation remain unverified. |
| Docker image build | **NOT TESTED** | Compose config parse only. |
| GitHub Actions before current changes | **PASS (prior revision only)** | Run #30 passed all four jobs and the PR showed 7/7 successful checks before the current Phase 3 changes. New code/report changes still need a fresh Actions run. |

## Coverage and limits

The backend suite exercises auth/token handling, upload validation, patient/document isolation, ingestion/jobs, retrieval, RAG and citations, OCR/text extraction, health checks, production configuration guards, and dependency fallback behavior with local fixtures. It does not establish connectivity to production providers or durable live processing.

The frontend suite verifies existing React/auth/API/UI unit coverage and a Vite build. It does not run the deployed workflow through both Vercel projects.

## Deployment status

No production deployment or provider mutation was performed. Render still needs an identified and verified PostgreSQL provider, existing Qdrant settings, approved CORS origin, real LLM credentials, and durable storage. Render reports that persistent disks are unsupported on the current Free plan. Two Vercel production projects remain active; `frontend` is the proposed canonical project, but the account-level single URL is not yet established. The second alias remains intact. PR checks for the current changes must pass before any merge or deployment.
