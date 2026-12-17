# Patient360 — Phase 18 Backend Test Report

- **Timestamp:** 2026-12-17T14:11:55Z (19:41:55 IST)
- **Git SHA Verified:** `6347c2a1765342b4983e19062cd2410b1c311a09` (`main` == `origin/main`)

## Verification Breakdown (Mocked vs Local Live vs Production Live)

### A. Static & Migration Integrity (Executed at `6347c2a` / post-final backend edits)
- `.venv\Scripts\python.exe -m ruff check .`: **PASS** (`All checks passed!`, `RUFF_EXIT=0`)
- `.venv\Scripts\python.exe -m mypy backend evaluation scripts`: **PASS** (`Success: no issues found in 106 source files`, `MYPY_EXIT=0`)
- `.venv\Scripts\python.exe -m pip check`: **PASS** (`No broken requirements found.`, `PIP_EXIT=0`)
- `.venv\Scripts\python.exe -m alembic heads` & `alembic history`: **PASS** (`3f7a9c1d2e40 (head)`, 5-revision linear chain)

### B. Automated Offline / Mocked / SQLite Backend Suite (`pytest --tb=short`)
- **Result:** **`397 passed, 12 skipped, 29 warnings in 40.51s`** (`PYTEST_EXIT=0`)
- Covers: auth & JWT lifecycle, RBAC & privilege-escalation prevention, patient isolation, production config & `CORS_ORIGINS` parsing, Gemini/Ollama/Mock provider gateway, document upload/ingestion/OCR safety, hybrid retrieval/BM25/RRF/citations/abstention, LangGraph workflows & HITL approval, evaluation benchmarks, health/readiness probes, and demo seeder safety/idempotency.
- **Explicitly Skipped (`12`):** `8` requiring live writeable Weaviate cluster (`test_hybrid_retrieval.py` [3], `test_phase5_1_remediation.py` [1], `test_phase9e1_remediation.py` [2], `test_vector_indexing.py` [2]) + `4` gated by `RUN_LIVE_INFRA_TESTS=1` (`test_phase2_live_infra.py` [2], `test_phase3_live_services.py` [1], `test_phase9a2_storage_integrity.py` [1]).

### C. Local Infrastructure / Non-Production Live Services
- **Weaviate Cloud Read-Only (`pytest tests/unit/test_weaviate_connection.py -v`):** **PASS** (`5 passed in 11.53s`)
- **Live Local Ollama (`$env:RUN_LIVE_INFRA_TESTS="1"; pytest tests/integration/test_phase3_live_services.py -v`):** **PASS** (`4 passed in 33.19s`)
- **Gemini Metadata Probe (`GeminiLLMProvider(model_name="gemini-2.5-flash-lite").check_health()`):** **PASS** (`(True, 615, 'Gemini (gemini-2.5-flash-lite) online')`)
- **Docker Local PG (`5433`) / Weaviate (`8080`):** **BLOCKED** (Docker Desktop daemon not running on host)

### D. Genuine Live Production Endpoint Verification (`6347c2a` at `2026-12-17T14:11:53Z`)
- `GET https://patient360-0uy1.onrender.com/` -> **200** (`845.2ms`, `ACAO: https://patient360-omega.vercel.app`)
- `GET https://patient360-0uy1.onrender.com/health` -> **200** (`642.8ms`)
- `GET https://patient360-0uy1.onrender.com/health/release` -> **200** (`652.1ms`, `git_commit_sha: 6347c2a1765342b4983e19062cd2410b1c311a09`, `environment: production`, `database_backend: postgresql`, `storage_mode: ephemeral`, `llm_provider: gemini`, `llm_model: gemini-2.5-flash-lite`)
- `GET https://patient360-0uy1.onrender.com/api/v1/health` -> **200** (`3440.4ms`)
- `GET https://patient360-0uy1.onrender.com/api/v1/health/ready` -> **200 HEALTHY** (`2354.8ms`, Neon `UP 695ms`, Weaviate `UP 146ms / 0 vectors`, Ephemeral storage `UP`, Gemini `UP 212ms`, Queue `UP 703ms`)
- `GET https://patient360-0uy1.onrender.com/api/v1/auth/demo-roles` -> **200** (`601.6ms`, 5 demo personas)
- **Live E2E Phase 7 Workflows (Doctor RAG w/ Gemini citations, timeline, contradictions, upload/delete, Patient isolation):** **BLOCKED PENDING APPROVAL** (Neon cohort has `0` seeded synthetic patients/documents until user approves seeding).
