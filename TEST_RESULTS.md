# Test Results

**Run date:** 2026-12-15
**Revision:** `f5f9e2d` on `codex/patient360-single-production`

## Local checks

| Check | Result | Details |
|---|---|---|
| `ruff check .` | **PASS** | All checks passed on the repair branch. |
| `mypy backend` | **PASS** | No issues in 97 source files. |
| `pytest -vv --tb=short` | **PASS** | 201 passed, 0 failed, 0 skipped/errors in 20.70s. One Starlette/AnyIO deprecation warning. Run with `.venv` Python outside the Windows sandbox because the first loopback integration test stalls inside it. |
| `npm run type-check` | **PASS** | TypeScript completed successfully. |
| `npm run test` | **PASS** | 7 files, 21 tests passed. |
| `npm run build` | **PASS** | Vite production bundle built successfully. |
| `docker compose -f deployment/docker-compose.prod.yml config --quiet` | **PASS WITH WARNINGS** | Parsed successfully. Unset local `SECRET_KEY` and `GEMINI_API_KEY` defaulted blank; Compose also noted obsolete `version`. No values were printed. |
| Render blueprint YAML parse | **PASS** | `render.yaml` parses; it requires production provider settings and has no demo seed command. |
| `git diff --check` | **PASS** | No whitespace errors after report cleanup. |
| Production safety guards | **PASS (local code)** | Reject unsafe demo/debug, SQLite, missing Qdrant credentials, localhost CORS, mock LLM, and non-persistent storage; no silent DB/Qdrant fallback; health readiness returns 503 on unhealthy dependencies. |
| Live Render production readiness | **FAIL** | Existing service reports SQLite, embedded Qdrant with 0 vectors, local non-durable storage, and mock LLM. Latest deploy failed. No changes deployed. |
| Vercel project consolidation | **BLOCKED** | Two projects currently create production aliases/checks. `frontend` is the proposed canonical project; no alias or provider automation was changed. |
| PostgreSQL/Qdrant live connectivity | **FAIL** | Render health reports SQLite and embedded Qdrant; provider connectivity is not established. |
| Production end-to-end workflows | **NOT TESTED** | No production accounts/documents were created. Live auth, upload/OCR, ingestion, retrieval, citations, persistence, and user isolation remain unverified. |
| Docker image build | **NOT TESTED** | Compose config parse only. |
| GitHub Actions on repair commit | **PASS** | Run #28 passed all 4 jobs. Four Node.js 20 action-runtime deprecation warnings were emitted. Both Vercel PR previews reported Ready. |

## Coverage and limits

The backend suite exercises auth/token handling, upload validation, patient/document isolation, ingestion/jobs, retrieval, RAG and citations, OCR/text extraction, health checks, production configuration guards, and dependency fallback behavior with local fixtures. It does not establish connectivity to production providers or durable live processing.

The frontend suite verifies existing React/auth/API/UI unit coverage and a Vite build. It does not run the deployed workflow through both Vercel projects.

## Deployment status

No production deployment or provider mutation was performed. Render still needs the existing PostgreSQL and Qdrant settings, approved CORS origin, real LLM configuration, and durable `/var/data/` storage. The second Vercel production alias remains untouched pending confirmation of its disposition. PR checks must pass before any merge or deployment.
