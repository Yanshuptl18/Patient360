# Patient360 — Phase 18 Bug Fix Report

- **Timestamp:** 2026-12-17T14:11:55Z (19:41:55 IST)
- **Git Code Commit Pushed & Verified Live:** `6347c2a1765342b4983e19062cd2410b1c311a09`

## Bugs Discovered & Fixed in Phase 18

### 1. Remote Database Accident Guard & Silent Fallbacks in Seeder (`scripts/seed_demo_data.py`)
- **Root Cause:** Local `.env` pairs `ENVIRONMENT=development` with Neon `DATABASE_URL` (`ep-falling-meadow...neon.tech`). Previously, running `scripts/seed_demo_data.py` would write directly to remote Neon without confirmation, silently fall back to SQLite `patient360_dev.db` on DB errors, call `Base.metadata.create_all()` bypassing Alembic migrations, skip Weaviate vector indexing on re-runs if SQL `Document` rows already existed, pass `patient_id=None` research chunks to Weaviate, and offer no safe opt-in or read-only `--dry-run` mode for `DEMO_ACCOUNTS_ENABLED=true` production demos.
- **Fix Applied:**
  - Added `_sanitized_db_target()` + `--confirm-remote` / `allow_remote=False` guard blocking accidental remote writes without explicit confirmation.
  - Added `--confirm-production-demo` (requiring `DEMO_ACCOUNTS_ENABLED=true`), `--dry-run` (strictly read-only preview), and `--skip-vectors`.
  - Refused silent SQLite fallback on remote/prod/non-fallback DBs and added PostgreSQL Alembic table presence checks (`_REQUIRED_SEED_TABLES`) instead of calling `Base.metadata.create_all()`.
  - Fixed re-run vector indexing so existing patient `DocumentChunk` rows are indexed cleanly (`spec["patient_id"] is not None`) while never passing research papers (`patient_id=None`) to `upsert_chunks()`.
- **Regression Tests:** `test_seed_demo_data_dry_run_performs_zero_writes` and `test_seed_demo_data_resyncs_vectors_for_existing_docs_and_skips_research_chunks` in `tests/unit/test_demo_seeder.py`.

### 2. Gemini Provider Quote Handling & Non-JSON Error Resilience (`backend/rag/llm.py`)
- **Root Cause:** `GeminiLLMProvider.__init__` only stripped spaces (not surrounding single/double quotes accidentally pasted into dashboards), and `generate_answer()` called `.json()` unconditionally on HTTP `400/401/403/404` responses (raising unhandled `JSONDecodeError` on non-JSON proxy/HTML error pages without `sanitize_text()`).
- **Fix Applied:** Added quote stripping in `__init__` and a shared `_extract_error_message()` helper with `sanitize_text()` across `400/401/403/404` and `check_health()`.
- **Regression Test:** `test_gemini_provider_trims_quotes_and_handles_non_json_error_responses` in `tests/unit/test_llm_providers.py`.

## Verification Summary
- `ruff check .`: Passed (`0`).
- `mypy backend evaluation scripts`: `0` errors across `106` files.
- `pytest --tb=short`: **`397 passed, 12 skipped in 40.51s`** (`PYTEST_EXIT=0`).
- Live Render (`6347c2a`) `/api/v1/health/ready`: **`200 HEALTHY`**.
