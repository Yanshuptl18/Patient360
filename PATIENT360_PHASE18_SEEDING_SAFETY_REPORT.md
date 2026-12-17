# Patient360 — Phase 18 Synthetic Data Seeding Safety Report

- **Timestamp:** 2026-12-17T14:11:55Z (19:41:55 IST)
- **Audited & Hardened Script:** `scripts/seed_demo_data.py` (commit `6347c2a1765342b4983e19062cd2410b1c311a09`)
- **Production Execution Status:** **NOT EXECUTED** (explicitly halted per Phase 3/Phase 18 requirement awaiting user approval)

## 1. Pre-Fix Safety Audit of `scripts/seed_demo_data.py` (9-Point Assessment)

1. **Database Tables Written To:** `users`, `patients`, `user_patient_permissions`, `documents`, `document_chunks`, `clinical_events`, `research_studies`.
2. **Synthetic Data Created (Synthetic Only — Zero Real PHI):**
   - Demo/RBAC user personas (`doctor`, `nurse`, `hospital_admin`, `patient`, `admin` — plus `reviewer`/`researcher` when legacy `DEMO_MODE=true` in dev).
   - 4 synthetic patients (`SYNTH-10001` Eleanor Vance, `SYNTH-10002` Marcus Thorne, `SYNTH-10003` Clara Oswald, `SYNTH-10004` Arthur Dent).
   - 10 curated synthetic PDFs (7 patient clinical documents + 3 NEJM trial summaries `FLAURA`, `EMPEROR-Reduced`, `DAPA-CKD`), 10 `DocumentChunk` rows, 7 `ClinicalEvent` rows (including 2 contradiction pairs), and 3 `ResearchStudy` rows.
3. **Weaviate Writes:** Upserts vectors into configured `WEAVIATE_COLLECTION_NAME` (`Patient360Chunks`) using deterministic chunk UUID5s.
4. **Delete / Overwrite Behavior:** Non-destructive (`INSERT` only when lookup finds no match); Weaviate uses deterministic UUID replace/insert per chunk ID.
5. **Original Re-Run Safety Defect Found:** On re-run when `Document` rows already existed in SQL (e.g., Weaviate empty after reset), `seed_demo_data.py` skipped `upsert_chunks` completely (`created_docs_map[...] = existing_doc` without indexing existing chunks), and previously sent `patient_id=None` research paper chunks to Weaviate causing `ValueError` warnings.
6. **Original Silent Fallback / Schema Bypass Defect Found:** `.env` locally pairs `ENVIRONMENT=development` with remote Neon `DATABASE_URL` (`ep-falling-meadow...neon.tech`). Previously, running `scripts/seed_demo_data.py` directly did NOT check whether the host was remote, silently fell back to SQLite `patient360_dev.db` on DB error, and called `Base.metadata.create_all()` bypassing Alembic.
7. **Original Production-Demo Mismatch Found:** Default `seed_demo_data()` blocks `ENVIRONMENT == "production"` cleanly (`RuntimeError` — preserved for existing security tests), with no opt-in CLI mechanism for an explicitly authorized `DEMO_ACCOUNTS_ENABLED=true` portfolio demo deployment.

## 2. Safety Fixes Implemented (`6347c2a`)

- **Remote DB Safety Guard (`_sanitized_db_target`, `--confirm-remote`):** Refuses to seed any non-local host (`localhost`/`127.0.0.1`/SQLite) unless `allow_remote=True` / `--confirm-remote` is supplied; logs sanitized `scheme://host/db` only (never credentials).
- **Explicit Production Demo Opt-In (`--confirm-production-demo`):** Preserves default `RuntimeError` in `production` (keeping `test_phase2_clean_config.py` passing) while permitting seeding when `--confirm-production-demo`, `--confirm-remote`, and `DEMO_ACCOUNTS_ENABLED=true` are all active (using `ensure_demo_user_and_permissions` for the 5 demo personas).
- **Alembic & Fallback Safety:** Never falls back silently to SQLite in production or when `ALLOW_DEV_FALLBACKS=false` or on remote hosts; verifies all 7 required Alembic tables exist on PostgreSQL instead of calling `Base.metadata.create_all()`.
- **Collection Validation & True Dry-Run (`--dry-run`):** Validates `v_store.collection_name == settings.WEAVIATE_COLLECTION_NAME`; `--dry-run` runs read-only `SELECT` checks with zero DB/file/Weaviate writes.
- **Weaviate Re-Sync Fix:** Loads existing chunks when documents already exist and indexes ONLY patient-scoped chunks (`spec["patient_id"] is not None`).

## 3. Unit Tests Verified (`tests/unit/test_demo_seeder.py`)

- `test_seed_demo_data_idempotent` — **PASS**
- `test_seed_demo_data_dry_run_performs_zero_writes` — **PASS** (verified 0 DB writes on isolated DB and remote Neon guard refusal without `--confirm-remote`)
- `test_seed_demo_data_resyncs_vectors_for_existing_docs_and_skips_research_chunks` — **PASS** (verified `7` patient chunks indexed, `0` research chunks sent to mocked Weaviate)

## 4. Approval Request Before Production Execution

Awaiting explicit user approval to seed **synthetic** demo data into production Neon + Weaviate Cloud `Patient360Chunks` using:
`.venv\Scripts\python.exe scripts\seed_demo_data.py --dry-run --confirm-remote` followed by `.venv\Scripts\python.exe scripts\seed_demo_data.py --confirm-remote` (since `.env` targets Neon `ep-falling-meadow...neon.tech`, or with `--confirm-production-demo` if `ENVIRONMENT=production`).
