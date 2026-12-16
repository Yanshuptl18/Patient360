# Patient360 — Phase 2 Local Infrastructure & Database Parity Report

**Date:** 2026-12-16  
**Project Root:** `E:\project\Patient360`  
**Branch:** `fix-workspaces-test` (no Git history modified, no migrations modified, no pushes or deploys performed)

---

## 1. PostgreSQL Configuration & Test Results

- **Existing Windows Service Preserved:** Windows `postgresql-x64-18` on port `5432` and all existing databases were left completely untouched.
- **Dedicated Local Docker PostgreSQL (Option B):**
  - Container name: `patient360_local_postgres` (`postgres:16-alpine`)
  - Host binding: `127.0.0.1:5433 -> 5432/tcp`
  - Persistent named volume: `patient360_local_pgdata` (`/var/lib/postgresql/data`)
  - Database name: `patient360_dev`
  - Credentials: Stored privately in local `.env` (not committed, not printed).
- **Live PostgreSQL Verification:**
  - `SELECT 1` connectivity verified.
  - Synthetic demo data seeded cleanly via `scripts/seed_demo_data.py` (8 RBAC personas, 4 synthetic patients `SYNTH-10001`..`SYNTH-10004`, 10 synthetic documents, 7 clinical events, 3 research trials).
  - Live CRUD & patient isolation test (`test_live_postgres_connectivity_and_crud_isolation` with `RUN_LIVE_INFRA_TESTS=1`) passed: created a temporary synthetic patient, verified `admin@patient360.org` has access and `patient@patient360.org` is denied, and cleaned up.

---

## 2. Alembic Migration Verification Results

- **Migration Chain Verified:**
  1. `d676e66d42c9` — `initial_schema`
  2. `c9d29162d685` — `add_agent_workflow_runs_table`
  3. `81482697eea8` — `add_ingestion_jobs_table` (`head`)
- **Upgrade on `patient360_dev`:** `alembic upgrade head` succeeded cleanly from empty DB to `81482697eea8 (head)`.
- **Schema Parity Check:** `alembic.autogenerate.compare_metadata(mc, Base.metadata)` returned `[]` (zero schema drift across all 11 application tables + `alembic_version`).
  - Verified tables, columns, foreign keys, indexes, and unique constraints on `agent_workflow_runs`, `audit_logs`, `clinical_events`, `document_chunks`, `documents`, `evaluation_runs`, `ingestion_jobs`, `patients`, `research_studies`, `user_patient_permissions`, `users`.
- **Disposable Downgrade/Upgrade Cycle:** Created disposable DB `patient360_alembic_test`, ran `alembic upgrade head` -> `alembic downgrade base` -> `alembic upgrade head` (all succeeded cleanly), then dropped `patient360_alembic_test`.
- **Existing migrations:** Untouched.

---

## 3. Qdrant Integration Results

- **Dedicated Local Docker Qdrant:**
  - Container name: `patient360_local_qdrant` (`qdrant/qdrant:latest`)
  - Host bindings: `127.0.0.1:6333 -> 6333/tcp`, `127.0.0.1:6334 -> 6334/tcp`
  - Persistent named volume: `patient360_local_qdrant_data` (`/qdrant/storage`)
- **Verification Results:**
  - `QdrantVectorStore` connected to `localhost:6333` with `is_embedded = False` (no silent in-memory fallback).
  - Created `patient360_chunks` collection (384-dim Cosine, HNSW `m=16`, `ef_construct=100`, payload indexes on `patient_id` and `document_id`) and indexed all 10 synthetic demo documents.
  - Verified 384-dimensional vector upsert, `query_points` retrieval, point deletion, and collection cleanup in both standalone script and `test_live_qdrant_and_fastembed_roundtrip`.

---

## 4. Embedding Verification Results

- **Model:** `BAAI/bge-small-en-v1.5` via `FastEmbedProvider` (`backend/vector/embeddings.py`).
- **Checks:** Verified `embed_documents()` and `embed_query()` produce 384-dimensional vectors and retrieve relevant clinical chunks from live Qdrant (`score=0.7384` in standalone probe; round-trip assertion passed in `test_live_qdrant_and_fastembed_roundtrip`).

---

## 5. Fallback Behavior Changes

- Added `ALLOW_DEV_FALLBACKS: bool = False` to `Settings` (`backend/core/config.py`), rejected in `validate_production_safety()` if `True` in `production`.
- **`backend/core/database.py` (`_create_robust_engine`):** In `development` mode, unreachable PostgreSQL now raises `RuntimeError` instead of silently falling back to `%TEMP%/patient360_runtime.db`, unless `ALLOW_DEV_FALLBACKS=true` is explicitly set (or `ENVIRONMENT=testing`).
- **`backend/vector/store.py` (`QdrantVectorStore.__init__`):** In `development` mode, unreachable Qdrant now raises `Patient360Exception` (`503 VECTOR_STORE_UNAVAILABLE`) instead of silently falling back to `QdrantClient(":memory:")`, unless `ALLOW_DEV_FALLBACKS=true` is explicitly set (or `ENVIRONMENT=testing`).
- Isolated unit/integration tests continue using `ENVIRONMENT=testing` (`sqlite:///./test_patient360.db` + `:memory:` Qdrant) without modification.

---

## 6. MyPy Fixes

- Fixed 2 `mypy` errors in `scripts/seed_demo_data.py`:
  - Line 167: `patients_map[str(p_data["mrn_synthetic"])] = existing`
  - Line 645: `assigned_doc = created_docs_map.get(str(s_spec["filename"]))`
- `mypy backend evaluation scripts` now passes with 0 errors across 101 source files.

---

## 7. Files Changed

- **Modified:**
  - `backend/core/config.py`
  - `backend/core/database.py`
  - `backend/vector/store.py`
  - `scripts/seed_demo_data.py`
  - `.env` (local-only, untracked; updated `POSTGRES_PORT=5433`, `POSTGRES_DB=patient360_dev`, `DATABASE_URL`, `DEMO_MODE=true`, `ALLOW_DEV_FALLBACKS=false`)
- **Added:**
  - `tests/integration/test_phase2_live_infra.py`

---

## 8. Remaining Issues and Risks

1. **Docker Port `5433` Co-tenancy:** Stopped container `careermind-db-5433` on the host also references `127.0.0.1:5433`; starting it while `patient360_local_postgres` is running would conflict. `patient360_local_postgres` uses its own unique container and volume (`patient360_local_pgdata`).
2. **Backend/LLM & OCR Verification Deferred to Phase 3:** Live Gemini/Ollama RAG, timeline extraction, LangGraph agent workflows, and Tesseract OCR are not yet verified against the live stack (scheduled for Phase 3).
3. **Production `docker-compose.prod.yml`:** Still needs alignment with `Settings.validate_production_safety()` in Phase 5.

---

## 9. Exact Commands Used and Results

| Check | Command | Result |
| :--- | :--- | :--- |
| **Alembic Upgrade (`patient360_dev`)** | `.venv\Scripts\python.exe -m alembic upgrade head` | Upgraded `-> d676e66d42c9 -> c9d29162d685 -> 81482697eea8 (head)` |
| **Schema Drift Check** | `alembic.autogenerate.compare_metadata(mc, Base.metadata)` | `[]` (0 differences across 11 tables) |
| **Disposable Downgrade/Upgrade** | `alembic upgrade head` -> `downgrade base` -> `upgrade head` on `patient360_alembic_test` | Passed; disposable DB dropped |
| **Demo Data Seeder** | `.venv\Scripts\python.exe scripts/seed_demo_data.py` | Seeded 8 users, 4 patients, 10 PDFs/vectors, 7 events, 3 trials |
| **Ruff Lint** | `.venv\Scripts\python.exe -m ruff check backend tests evaluation scripts` | `All checks passed!` |
| **MyPy Type Check** | `.venv\Scripts\python.exe -m mypy backend evaluation scripts` | `Success: no issues found in 101 source files` |
| **Live-Service Integration Tests** | `$env:RUN_LIVE_INFRA_TESTS="1"; .venv\Scripts\python.exe -m pytest tests/integration/test_phase2_live_infra.py -v` | `5 passed in 29.51s` (real Postgres + real Qdrant + FastEmbed + fallback checks) |
| **Offline / Mocked Pytest Suite** | `.venv\Scripts\python.exe -m pytest --tb=short` | `231 passed, 2 skipped in 23.02s` (2 live-infra tests skipped when `RUN_LIVE_INFRA_TESTS` unset) |

---

*Stopped after Phase 2. Awaiting user review before beginning Phase 3.*
