# Test Results

**Run date:** 2026-12-15
**Revision tested:** merged baseline `c5a9724` (local verification; report-only changes made afterward)

## Local checks

| Check | Result | Details |
|---|---|---|
| `ruff check .` | **PASS** | All checks passed. |
| `mypy backend` | **PASS** | No issues in 97 source files. |
| `pytest -vv --tb=short` | **PASS** | 195 passed, 0 failed, 0 skipped/errors; 20.57 seconds. One Starlette/AnyIO deprecation warning. Windows sandbox run stalled on the first loopback integration test; rerun outside the sandbox completed. |
| `npm run type-check` | **PASS** | TypeScript completed successfully. |
| `npm run test` | **PASS** | 7 files, 21 tests passed. |
| `npm run build` | **PASS** | Vite production bundle built successfully. |
| `docker compose -f deployment/docker-compose.prod.yml config --quiet` | **PASS WITH WARNINGS** | Configuration parsed. Local `SECRET_KEY` and `GEMINI_API_KEY` were unset and defaulted blank for this validation; Compose also warned `version` is obsolete. No secrets were printed. |
| `git diff --check` | **PASS** | No whitespace errors at time of verification; rerun after final report edits. |
| Production configuration correctness | **FAIL (checked-in Render blueprint)** | Current `render.yaml` enables demo mode/seeding, SQLite and mock LLM, and does not define Qdrant credentials, durable document storage, or a health check. See `RENDER_PRODUCTION_AUDIT.md`. |
| Live Vercel/Render/PostgreSQL/Qdrant checks | **BLOCKED** | Provider account access unavailable; public URL fetches were inaccessible. No production data or accounts were touched. |
| Docker image build | **NOT TESTED** | Compose parse only; no image build executed. |
| Production end-to-end workflows/performance | **NOT TESTED** | Must be run against verified live providers using synthetic accounts/documents. |

## Coverage represented by local suite

The passing backend suite includes auth/token expiry, document validation and access isolation, ingestion/jobs, patient isolation, hybrid and vector retrieval, grounded RAG and citations, OCR/text extraction, and security checks, using local test fixtures. These passes do not verify production database connectivity, provider credentials, durable storage, worker behavior, or live frontend-to-backend communication.

The passing frontend suite verifies existing React/auth/API/UI unit coverage and a production Vite build. It does not exercise the live Vercel rewrite or Render service.

## GitHub Actions

The repository workflow defines Ruff, MyPy, backend pytest, frontend build, and Docker Compose configuration checks. GitHub PR #1 is confirmed merged into `main`. The GitHub connector returned no workflow run or status checks for the merge commit queried. A previous successful PR check run is documented in the historical report, but it is not treated as a current-main run. CI for this consolidation branch is pending its push/PR.
