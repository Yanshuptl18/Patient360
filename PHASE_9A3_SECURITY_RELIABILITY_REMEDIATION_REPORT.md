# Patient360 Phase 9A.3 — Security and Reliability Remediation Report

**Date:** 2026-12-16
**Project Directory:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`
**Scope:** Independently verify the Phase 9A.1 / 9A.2 findings against the code, then remediate the remaining verified findings for Priorities A–E.
**Mode:** Local, non-destructive. No commits, pushes, deployments, secret exposure, or real patient data.

---

## 1. Executive summary

Phase 9A.3 re-verified every finding from `PHASE_9A1_SECURITY_REVIEW_REPORT.md`, `PHASE_9A_APPLICATION_HARDENING_REPORT.md`, and the Phase 9A.2 storage fix report against the actual code and tests, then fixed the findings that were still present:

1. **Priority A (JWT/auth):** logout revocation is fail-closed (a revocation DB failure returns a controlled 503 and never reports success), access/refresh tokens share one `sid` session claim so a concurrent refresh cannot mint a usable token after logout, token-type enforcement was completed on `/metrics`, and the frontend stores no refresh token and treats `patient360:auth-expired` as a session clear.
2. **Priority B (RAG isolation):** `HybridRetrievalService.search()` now revalidates every merged RRF result against live SQL records (active document, matching `chunk_id` + `document_id`, owning patient) before reranking/prompt/citation generation. SQL errors fail closed (empty results).
3. **Priority C (proxy/rate limit):** `get_client_ip` was verified to trust `X-Forwarded-For` only from peers in `TRUSTED_PROXY_IPS`, select the right-most untrusted hop, and fall back safely on malformed input; production guidance was added to `render.yaml`, `deployment/docker-compose.prod.yml`, and `deployment/nginx/nginx.conf`, plus new unit tests.
4. **Priority D (upload/download):** the upload path now streams in bounded 1 MiB chunks, stops as soon as the configured maximum is exceeded (413 `FILE_TOO_LARGE`), and closes the parser's spooled upload file even on rejection. `Content-Disposition` is sanitized (quotes, backslash, `/`, CR/LF removed, length capped) and carries an RFC 5987 `filename*=UTF-8''...` parameter alongside a quoted ASCII fallback.
5. **Priority E (background jobs):** duplicate prevention is now database-backed (`active_document_id` unique for queued/processing rows), claiming is an atomic conditional `UPDATE`, jobs carry a renewable lease (`lease_owner`, `lease_expires_at`) with a heartbeat thread, expired/crashed leases are recovered safely (live leases are never stolen), retry transitions are atomic and idempotent, and ingest/recover/async/retry endpoints now require write-level permission on the document's dossier.

Verification (all offline): **303 tests collected, 299 passed, 4 skipped** (the 4 skips are the pre-existing opt-in live tests). With `RUN_LIVE_INFRA_TESTS=1`: **303 passed, 0 skipped**. Ruff: clean. MyPy: 100 files, no issues. Frontend type-check clean, Vitest 8 files / 24 tests, Vite build success. Alembic upgrade/downgrade/re-upgrade verified on an isolated synthetic SQLite DB, `alembic check` clean, and the legacy duplicate backfill was verified on a seeded isolated DB.

**Verdict: FIX VERIFIED** (with the limitations listed in section 14 documented).

---

## 2. Initial Git status and baseline

| Item | Value |
| :--- | :--- |
| Branch | `main` |
| HEAD (base) | `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged throughout; `git log -1 --oneline` = `1018b8c Merge verified Patient360 security and reliability improvements`) |
| Staged files | 0 (none before or after) |
| Commits / pushes / deployments | None |
| Baseline (offline) | 270 passed, 4 skipped (274 collected) |
| Baseline Ruff | clean |
| Baseline MyPy | 100 files, no issues |
| Baseline live infra suite | 5 passed |

All pre-existing untracked reports were preserved (no overwrite, no deletion).

### 2.1 Baseline command evidence

| Check | Command | Result |
| :--- | :--- | :--- |
| Offline pytest (baseline) | `.\.venv\Scripts\python.exe -m pytest tests -q` | 270 passed, 4 skipped |
| Ruff (baseline) | `.\.venv\Scripts\python.exe -m ruff check .` | All checks passed! |
| MyPy (baseline) | `.\.venv\Scripts\python.exe -m mypy backend` | Success: no issues found in 100 source files |

### 2.2 Phase 9A.3 working tree (end of phase)

**Modified tracked files (27):**

| File |
| :--- |
| `.env.example` |
| `backend/api/deps.py` |
| `backend/api/v1/auth.py` |
| `backend/api/v1/documents.py` |
| `backend/api/v1/rag.py` |
| `backend/core/config.py` |
| `backend/core/exceptions.py` |
| `backend/core/security.py` |
| `backend/documents/service.py` |
| `backend/documents/storage.py` |
| `backend/ingestion/service.py` |
| `backend/jobs/service.py` |
| `backend/main.py` |
| `backend/models/__init__.py` |
| `backend/models/job.py` |
| `backend/patients/deletion.py` |
| `backend/retrieval/service.py` |
| `backend/schemas/auth.py` |
| `deployment/docker-compose.prod.yml` |
| `deployment/nginx/nginx.conf` |
| `frontend/src/__tests__/api.test.ts` |
| `frontend/src/features/auth/AuthContext.tsx` |
| `frontend/src/services/api.ts` |
| `render.yaml` |
| `tests/conftest.py` |
| `tests/integration/test_neon_postgres_compatibility.py` |
| `tests/unit/test_security.py` |

**New untracked files (9 code/test/migration files):**

| File |
| :--- |
| `alembic/versions/3f7a9c1d2e40_add_ingestion_job_lease_and_active_lock.py` |
| `alembic/versions/9a1b2c3d4e5f_add_token_revocations_table.py` |
| `backend/auth/revocation.py` |
| `backend/core/rate_limit.py` |
| `backend/models/token_revocation.py` |
| `tests/integration/test_phase9a2_storage_integrity.py` |
| `tests/integration/test_phase9a3_remediation.py` |
| `tests/integration/test_phase9a_hardening.py` |
| `tests/unit/test_rate_limit.py` |

**Pre-existing untracked reports (16, all preserved):** `GIT_INTEGRATION_PLAN.md`, `PHASE_0_AUDIT_REPORT.md`, `PHASE_1_SECURITY_REPORT.md`, `PHASE_2_INFRASTRUCTURE_REPORT.md`, `PHASE_3_1_RELIABILITY_REPORT.md`, `PHASE_3_BACKEND_RAG_AGENT_REPORT.md`, `PHASE_4_FRONTEND_REPORT.md`, `PHASE_5_1_REMEDIATION_REPORT.md`, `PHASE_5_PRODUCTION_READINESS_REPORT.md`, `PHASE_6_1_FINAL_PRE_INTEGRATION_REPORT.md`, `PHASE_6_GIT_RELEASE_AUDIT_REPORT.md`, `PHASE_8_PRODUCTION_READINESS_AUDIT.md`, `PHASE_9A1_SECURITY_REVIEW_REPORT.md`, `PHASE_9A2_CRITICAL_STORAGE_FIX_REPORT.md`, `PHASE_9A_APPLICATION_HARDENING_REPORT.md`, `RELEASE_CHANGE_INVENTORY.md`.

**Test-file update (necessary, not a weakening):** `tests/integration/test_neon_postgres_compatibility.py` asserted the Alembic head was `9a1b2c3d4e5f`; a new migration (`3f7a9c1d2e40`) makes the head `3f7a9c1d2e40`. The assertion was updated to the new head.

---

## 3. Findings independently verified

Verified findings and their disposition (evidence in the sections below):

| Finding (source) | Finding | Disposition |
| :--- | :--- | :--- |
| R1-5 (9A.1) | Logout revocation write can fail open when the DB is unavailable | **Fixed** — `_record_revocation` raises a controlled `Patient360Exception` (503 `REVOCATION_UNAVAILABLE`); logout never reports success on revocation failure. |
| R1-6 (9A.1) | Concurrent refresh/logout can mint a usable token after logout | **Fixed** — access/refresh tokens share a `sid`; logout revokes the session; refresh and authenticated use check both `jti` and `sid`. |
| A3 (task) | Access-only endpoints accept refresh tokens; refresh endpoints accept access tokens | **Fixed** — `/metrics` uses `decode_token(..., expected_type="access")`; refresh path accepts only refresh tokens; decoder errors no longer leak PyJWT internals. |
| R4-12 (9A.1) | `Content-Disposition` uses an unescaped document title | **Fixed** — sanitized title + quoted ASCII fallback + RFC 5987 `filename*=UTF-8''...`. |
| R4-11 (task) | Upload read into memory before size check | **Fixed** — bounded chunked stream read; 413 as soon as the limit is exceeded; spooled upload file closed. |
| R3-3 (9A.1) | Duplicate dispatch prevention is process-local only | **Fixed** — `active_document_id` unique constraint (DB) plus atomic claim `UPDATE`; concurrent enqueue/retry races resolved via `IntegrityError` handling. |
| R3-4 (9A.1) | Startup recovery marks all active jobs failed | **Fixed (safe form)** — startup recovery is lease-aware; only expired leases (or stale lease-less legacy rows) are failed. |
| R3-6 (9A.1) | Long-running job can be marked stale and duplicated | **Fixed** — lease (300 s default) + heartbeat (60 s default); a live lease is never stolen; lease expiry makes the job recoverable. |
| R3-10 (9A.1) | Ingest/recover/async/retry endpoints require only read permission | **Fixed** — write-level permission now required for `ingest`, `recover`, `ingest-async` (enqueue), and `retry`; job status reads remain `read`. |
| R4-8 / R4-10 (9A.1) | Vector/BM25 cleanup is best-effort; deleted content can remain retrievable | **Fixed in earlier phases; re-verified** — SQL revalidation (Priority B) is the authoritative filter; physical vector/BM25 cleanup behavior unchanged from Phase 9A. |
| Proxy/rate-limit (Phase 9A.1 verification notes) | XFF blindly trusted; all users behind a proxy shared one bucket | **Verified safe; production config documented** — see section 9. |
| R4-6 (9A.1) | Upload deduplication is non-atomic (no unique constraint) | **Not fixed (by design decision)** — Phase 9A.2's reference-aware reclamation keeps shared binaries safe; a DB unique constraint on `(file_hash_sha256, patient_id)` was judged unnecessary for this phase. Documented in section 15. |

---

## 4. Changes implemented

### 4.1 Priority A — JWT and authentication security

Files: `backend/core/security.py`, `backend/schemas/auth.py`, `backend/auth/revocation.py` (new), `backend/models/token_revocation.py` (new), `backend/api/deps.py`, `backend/api/v1/auth.py`, `backend/main.py`, `frontend/src/features/auth/AuthContext.tsx`, `frontend/src/services/api.ts`, `frontend/src/__tests__/api.test.ts`.

- `decode_token` now catches only PyJWT's `InvalidTokenError`/`ExpiredSignatureError` families; a type check after decode preserves the `"Invalid token type"` message. No decoder-internal exception text is leaked.
- `create_access_token` / `create_refresh_token` accept a `session_id` and embed a `sid` claim. All login/OTP/demo flows share one generated `sid`; the refresh endpoint preserves the `sid`.
- `backend/auth/revocation.py` adds `_record_revocation`, `is_session_revoked`, and `is_token_or_session_revoked`. Session revocation rows are stored with `token_type="session"` and `expires_at = now + REFRESH_TOKEN_EXPIRE_DAYS` so they outlive any access token minted under that session; duplicate inserts are tolerated; purge still deletes only expired rows.
- `backend/api/deps.py` and the metrics path check `is_token_or_session_revoked`; on DB failure the check fails closed (raises).
- Logout: revokes the presented access token and, when a refresh token is supplied, that refresh token; otherwise the shared session revocation still applies. The revocation write failure path returns a controlled 503 (`REVOCATION_UNAVAILABLE`) and the route does not report `LOGGED_OUT`.
- Frontend: no refresh token is stored; `patient360:auth-expired` clears the access token and logs out; logout sends only the access token (no refresh token), which is safe because the session is revoked durably.

### 4.2 Priority B — RAG retrieval and document isolation

File: `backend/retrieval/service.py`.

- Added `revalidate_chunks(...)` which, for each merged `(chunk_id, document_id)` candidate, joins `DocumentChunk` and `Document` and requires `Document.is_deleted == False`, `Document.patient_id == patient_id`, and matching ids.
- Applied in `HybridRetrievalService.search()` after RRF merge and before reranking/prompt/citation construction. Any SQL error, or a missing DB session, makes the search fail closed (empty results).
- All real callers (`backend/rag/service.py`, `backend/agents/tools.py`, `backend/api/v1/vector.py`) pass the DB session.

### 4.3 Priority C — trusted proxy and rate limiting

Files: `backend/core/rate_limit.py`, `backend/core/config.py`, `.env.example`, `render.yaml`, `deployment/docker-compose.prod.yml`, `deployment/nginx/nginx.conf`, `tests/unit/test_rate_limit.py`.

- Verified (unchanged code, now tested): `get_client_ip` returns the socket peer unless the direct peer is in `TRUSTED_PROXY_IPS`; with a chain it selects the right-most untrusted hop; malformed entries fall back to the socket peer; `X-Real-IP` is never used.
- Documentation: `.env.example` and `render.yaml` explain that Render's proxy IPs are not stable/published, so leaving `TRUSTED_PROXY_IPS` empty degrades to one shared bucket; for Compose production, `TRUSTED_PROXY_IPS: 172.16.0.0/12` was set so nginx's `X-Forwarded-For` is honored; `render.yaml` gained a `TRUSTED_PROXY_IPS` env entry (sync: false).

### 4.4 Priority D — upload memory and Content-Disposition safety

File: `backend/api/v1/documents.py`.

- `_read_upload_bounded(file, max_bytes)` reads in `_UPLOAD_READ_CHUNK_BYTES` (1 MiB) chunks and raises `Patient360Exception` (413, code `FILE_TOO_LARGE`) as soon as the accumulated bytes exceed the limit. The limit is enforced from the stream, not from `Content-Length`.
- On any exit from the read (including the 413 path), `await file.close()` is called (suppressed) to release the parser's spooled temp file.
- `_content_disposition(title)` removes `"`, `\`, `/`, CR, LF; caps the cleaned title at 180 chars (falling back to `document.pdf`); builds a quoted ASCII fallback and an RFC 5987 `filename*=UTF-8''...` percent-encoded value.
- Download storage `OSError` is mapped to `503 STORAGE_UNAVAILABLE` (existing behavior for `FileNotFoundError` → 404 `FILE_MISSING` preserved).

### 4.5 Priority E — background job reliability

Files: `backend/models/job.py`, `backend/jobs/service.py`, `backend/ingestion/service.py`, `backend/core/config.py`, `backend/main.py`, `alembic/versions/3f7a9c1d2e40_add_ingestion_job_lease_and_active_lock.py` (new).

Model/migration (`ingestion_jobs`):
- New columns: `active_document_id` (String(36), nullable, **unique** index, set while a job is queued/processing), `lease_owner` (String(36), nullable), `lease_expires_at` (DateTime(timezone=True), nullable, indexed).

`backend/jobs/service.py`:
- `_ACTIVE_STATUSES = ("queued", "processing")`.
- `_require_write_access(db, user, document)`: rejects users without write permission on the document's patient dossier (used by enqueue).
- `_active_job_for_document(db, document_id)`: returns the single active job for a document.
- `recover_stale_jobs(db, document_id=None, include_all_active=False)`: lease-aware. A `processing` job with a valid lease is never failed; a `processing` job with an expired lease (or a lease-less legacy row older than `INGESTION_JOB_STALE_SECONDS`), or a `queued` job older than the stale threshold, is marked `failed` and its document (if still `processing`/`indexing`) is failed too. `include_all_active=True` remains an explicit single-instance maintenance mode.
- `enqueue_ingestion_job`: first reconciles stale leases for the document, requires document access, requires write access, returns the existing active job if one exists (idempotent, no second dispatch), otherwise inserts a queued job with `active_document_id=doc.id`; an `IntegrityError` on commit means another process won the race and its job is returned.
- `_execute_background_job(job_id, document_id, user_id)`: loads the job and user; if the user is missing the job is dead-lettered; otherwise atomically claims via a conditional `UPDATE ... WHERE status == "queued"` (also increments `attempts`, sets `active_document_id`, `lease_owner`, `lease_expires_at = now + INGESTION_JOB_LEASE_SECONDS`), starts a heartbeat thread, runs `ingest_document`, then marks the job `completed` and clears the lease fields (only if the lease is still owned by this worker). A duplicate dispatch finds the job no longer `queued` and returns without running the pipeline. On exception, the job is failed (`failed` or `dead_letter` at `max_attempts`) only if this worker still owns the lease; otherwise it is left untouched.
- `renew_job_lease(db, job_id, owner)`: owner-scoped update that extends `lease_expires_at` to now + lease seconds; returns `False` for other owners or non-processing jobs.
- `_start_heartbeat(job_id, owner)`: daemon thread renewing the lease every `INGESTION_JOB_HEARTBEAT_SECONDS` (default 60) until the job's worker stops it.
- `get_ingestion_job(db, job_id, current_user, min_permission="read")`; `retry_ingestion_job` calls it with `min_permission="write"`, reconciles stale leases, then transitions the job to `queued` with a single conditional `UPDATE ... WHERE status NOT IN (queued, processing)`, resets `attempts` to 0, and returns the existing job if a concurrent retry already took the transition.
- `backend/ingestion/service.py`: `_require_write_access` is enforced in the ingestion and recovery locked paths.
- `backend/main.py`: startup reconciliation now calls `recover_stale_jobs(recovery_db)` (lease-aware) instead of `include_all_active=True`.
- Settings added: `INGESTION_JOB_LEASE_SECONDS = 300`, `INGESTION_JOB_HEARTBEAT_SECONDS = 60`.

Migration `3f7a9c1d2e40`:
- Adds the three columns.
- Backfills `active_document_id` for pre-existing queued/processing rows; if legacy duplicates exist for one document, the most recently updated row is kept and the others are marked `failed` with `error_message = 'Superseded by a newer active job during lease migration.'` and `active_document_id = NULL`.
- Creates the unique index on `active_document_id` (after backfill) and a non-unique index on `lease_expires_at`.
- `downgrade` drops the indexes and the three columns.

---

## 5. Files changed and purpose

See the inventory in section 2.1/2.2. Purpose highlights:

| Area | File | Purpose |
| :--- | :--- | :--- |
| Auth/decoder | `backend/core/security.py` | Narrow exception handling; no decoder-detail leakage; token-type check preserved. |
| Token schema | `backend/schemas/auth.py` | Request/response models for logout/refresh with `sid`-aware behavior. |
| Revocation service | `backend/auth/revocation.py` (new), `backend/models/token_revocation.py` (new) | Durable revocation, session revocation, fail-closed checks, purge. |
| API deps/auth | `backend/api/deps.py`, `backend/api/v1/auth.py` | Revocation checks on every authenticated request; shared session id; logout semantics. |
| Metrics | `backend/main.py` | `/metrics` accepts access tokens only; checks token+session revocation; 401/503 mapping. |
| Retrieval | `backend/retrieval/service.py` | SQL revalidation of merged retrieval results. |
| Rate limit | `backend/core/rate_limit.py` (new), `backend/core/config.py` | Trusted-proxy client IP resolution; limiter used by login/RAG. |
| Proxy config | `.env.example`, `render.yaml`, `deployment/docker-compose.prod.yml`, `deployment/nginx/nginx.conf` | Documented `TRUSTED_PROXY_IPS` requirements. |
| Upload/download | `backend/api/v1/documents.py` | Bounded upload read, temp-file close, safe `Content-Disposition`. |
| Ingestion permissions | `backend/ingestion/service.py` | Write-permission requirement for ingest/recover. |
| Jobs | `backend/jobs/service.py`, `backend/models/job.py`, `backend/core/config.py`, `backend/main.py`, migration (new) | DB-backed atomic claim, lease/heartbeat, safe stale recovery, atomic retry, write permission. |
| Tests | `tests/integration/test_phase9a3_remediation.py` (new, 25 tests), `tests/unit/test_rate_limit.py` (new, 11 tests), `tests/integration/test_phase9a_hardening.py`, `tests/integration/test_phase9a2_storage_integrity.py`, `tests/integration/test_async_jobs.py`, `tests/integration/test_neon_postgres_compatibility.py` | Phase 9A.3 regression tests; the neon head assertion was updated for the new migration. |

---

## 6. Database/schema changes

A single Alembic migration was required (job leasing + atomic active-job lock):

- Revision `3f7a9c1d2e40`, revises `9a1b2c3d4e5f`.
- `ingestion_jobs` gains: `active_document_id` (unique index on non-null values), `lease_owner`, `lease_expires_at` (indexed).
- Backfill of legacy duplicate active rows before the unique index is created.
- `downgrade` drops the index and the three columns.

No other schema changes.

Verification performed on an isolated synthetic SQLite DB (file created for the test only, then removed):

| Step | Command / action | Result |
| :--- | :--- | :--- |
| Upgrade head on empty DB | `.\.venv\Scripts\python.exe -m alembic upgrade head` (with `DATABASE_URL=sqlite:///phase9a3_migration_test.db`) | All 5 revisions applied; new columns and indexes present |
| Downgrade one | `alembic downgrade -1` | `3f7a9c1d2e40 -> 9a1b2c3d4e5f` |
| Re-upgrade | `alembic upgrade head` | Re-applied `3f7a9c1d2e40` |
| `alembic check` | `alembic check` | `No new upgrade operations detected.` |
| Legacy duplicate backfill | Seeded two `queued` rows sharing one `document_id` at revision `9a1b2c3d4e5f`, then upgraded | One row kept with `active_document_id='doc-1'`; the other marked `failed` with the supersede message and `active_document_id=NULL`; unique index created |

The full offline suite also includes `tests/integration/test_neon_postgres_compatibility.py`, which runs `alembic upgrade head` / `downgrade base` / `upgrade head` against an empty SQLite DB and asserts all model tables exist after each step.

---

## 7. Authentication security improvements

(See section 4.1 for details and tests.)

- **Fail-closed logout revocation:** `_record_revocation` failures raise a controlled 503 (`REVOCATION_UNAVAILABLE`); duplicate revocation inserts are tolerated (`IntegrityError` → idempotent no-op).
- **Shared session id:** login/OTP/demo flows mint one `sid`; access and refresh tokens both carry it; logout revokes the session; refresh and authenticated request paths check both `jti` and `sid`.
- **Token type enforcement:** `/metrics` decodes with `expected_type="access"`; refresh endpoint rejects access tokens; decoder no longer leaks PyJWT error internals.
- **Frontend:** no refresh token is persisted; `patient360:auth-expired` triggers the same session clear as logout; concurrent 401 handling was verified to dispatch the auth-expired event once and to assert no refresh token is stored.

Tests: `test_decode_token_does_not_echo_decoder_internals`, `test_metrics_rejects_refresh_token`, `test_logout_revokes_shared_session_without_sending_refresh_token`, `test_refresh_minted_before_logout_is_rejected_after_logout`, `test_revocation_persistence_failure_raises_controlled_503`, `test_logout_route_does_not_report_success_when_revocation_fails` (file `tests/integration/test_phase9a3_remediation.py`).

---

## 8. RAG isolation improvements

(See section 4.2 for details.)

- Retriever output is revalidated against SQL: a chunk is kept only if a live (non-deleted) `Document` exists with the same `patient_id` and the same `chunk_id` and `document_id`.
- Filtered results feed reranking, prompt construction, and citations; citations for rejected chunks are never `supported`.
- SQL revalidation failure (exception or missing DB session) fails closed: no results, no prompt content from unvalidated chunks.

Tests: `test_hybrid_retrieval_drops_deleted_stale_and_cross_patient_chunks`, `test_hybrid_retrieval_fails_closed_when_sql_revalidation_errors`, `test_rag_prompt_and_citations_exclude_soft_deleted_chunk`.

---

## 9. Proxy/rate-limit improvements

(See section 4.3 for details.)

- No code change to `get_client_ip` was required in this phase (it was verified against the requirements); the missing pieces were production documentation and tests.
- `.env.example` documents that `TRUSTED_PROXY_IPS` must contain the proxy IP/CIDR(s), warns not to trust a range that also contains direct clients, and notes the in-process limiter degradation for multi-replica deployments.
- `render.yaml` documents that Render's proxy addresses are not stable/published; leaving the value empty safely ignores XFF (one shared bucket).
- `deployment/docker-compose.prod.yml` sets `TRUSTED_PROXY_IPS: ${TRUSTED_PROXY_IPS:-172.16.0.0/12}` (nginx is the only published ingress); `deployment/nginx/nginx.conf` carries an explanatory comment.
- New tests in `tests/unit/test_rate_limit.py`: XFF ignored without trusted proxy, ignored when the direct peer is untrusted, trusted proxy without XFF uses the direct peer, `X-Real-IP` never trusted, spoofed left-most hop ignored (right-most untrusted hop selected), malformed entries fall back, and distinct clients behind a trusted proxy get independent limits.

---

## 10. Upload/download improvements

(See section 4.4 for details.)

New tests in `tests/integration/test_phase9a3_remediation.py`:

- `test_bounded_upload_read_rejects_by_actual_bytes_not_declared_length` (fake chunked upload, max_bytes=10, stream has 18 bytes → 413 `FILE_TOO_LARGE`).
- `test_bounded_upload_read_accepts_file_exactly_at_limit` (10 bytes with max 10 → accepted).
- `test_oversized_upload_is_rejected_without_persisting_document` (monkeypatched 1 MB limit; oversized stream → 413; no document row).
- `test_download_content_disposition_escapes_user_controlled_title` (crafted title with `"`, CR, LF, path separators, and a Unicode name; asserts no CR/LF, exactly one `filename="`, `filename*=UTF-8''` present, no injected header, byte-identical download).
- `test_content_disposition_preserves_normal_titles` (`filename="Annual Report.pdf"` + `filename*=UTF-8''Annual%20Report.pdf`).
- `test_content_disposition_falls_back_for_empty_title` (falls back to `document.pdf`).

Existing upload/download regression tests (normal PDF upload, download, cross-patient access) continue to pass.

---

## 11. Background-job reliability improvements

(See section 4.5 for details.)

New tests in `tests/integration/test_phase9a3_remediation.py`:

- `test_only_one_active_job_per_document_is_enforced_by_database` (second row with the same `active_document_id` raises `IntegrityError`).
- `test_enqueue_returns_existing_active_job_without_dispatch` (enqueue while active returns the same job; no dispatch).
- `test_two_workers_cannot_process_the_same_job_twice` (two worker invocations; pipeline runs once; job ends `completed` with `attempts == 1`).
- `test_expired_lease_is_recovered_while_live_lease_is_preserved` (expired lease job failed; live-lease job untouched; document statuses updated accordingly).
- `test_renew_job_lease_is_owner_scoped` (other owners rejected; owner renewal extends the lease).
- `test_active_job_heartbeat_renews_lease` (heartbeat thread renews for its owner and stops cleanly).
- `test_crashed_worker_job_is_recoverable_after_lease_expiry` (crashed worker's job failed after lease expiry; document failed).
- `test_missing_user_marks_job_dead_letter` (nonexistent requesting user → `dead_letter` with a clear message).
- `test_retry_transitions_atomically_and_is_idempotent` (first retry → `queued`, attempts reset; second retry is a no-op returning the same job).
- `test_read_only_user_cannot_trigger_ingest_recover_or_async` (read-only user: ingest/recover/ingest-async → 403; job status read → 200).

Existing job tests (`tests/integration/test_async_jobs.py`, `tests/integration/test_phase9a_hardening.py`, `tests/integration/test_ingestion.py`, `tests/integration/test_postgres_lifecycle.py`) pass unchanged, confirming job status semantics, dedup, retry, and startup reconciliation behavior are preserved.

---

## 12. Phase 9A.2 storage fix regression verification

The Phase 9A.2 guarantees were re-run as part of the full suite (`tests/integration/test_phase9a2_storage_integrity.py`: 11 tests, 10 offline + 1 opt-in live) and the targeted document/job/ingestion suites.

Preserved and re-verified:

- Reference-aware binary reclamation (`delete_binary_if_unreferenced` counts active `Document` rows by `file_path`; unlink only when none remain).
- PostgreSQL transaction-scoped advisory lock for the binary critical section (unchanged in `backend/documents/service.py`).
- Upload/delete synchronization via `binary_write_lock` (unchanged).
- Cascade purge order (relational commit first, then reference-aware reclamation).
- Content-addressed paths and dedup behavior (unchanged).
- Orphan retention semantics (unchanged; disk-only orphans are never served).

No Phase 9A.2 code was modified in this phase; the job-lease work added a migration for `ingestion_jobs` only, which does not touch the document/storage code paths.

---

## 13. Exact test commands and results

All backend commands run from `E:\project\Patient360` with `.\.venv\Scripts\python.exe` (Python 3.11.9). Frontend commands run from `E:\project\Patient360\frontend`.

| Check | Command | Exit | Result |
| :--- | :--- | :--- | :--- |
| Ruff (whole repo) | `.\.venv\Scripts\python.exe -m ruff check .` | 0 | All checks passed! |
| MyPy | `.\.venv\Scripts\python.exe -m mypy backend` | 0 | Success: no issues found in 100 source files |
| Full offline pytest | `.\.venv\Scripts\python.exe -m pytest tests -q` | 0 | 303 collected; **299 passed, 4 skipped** |
| Full pytest with live infra | `$env:RUN_LIVE_INFRA_TESTS="1"; .\.venv\Scripts\python.exe -m pytest tests -q` | 0 | **303 passed, 0 skipped** |
| Targeted set (rate limit + phase9a3 + async jobs + phase9a_hardening + ingestion + documents + postgres_lifecycle + phase9a2_storage_integrity) | `.\.venv\Scripts\python.exe -m pytest tests\unit\test_rate_limit.py tests\integration\test_phase9a3_remediation.py tests\integration\test_async_jobs.py tests\integration\test_phase9a_hardening.py tests\integration\test_ingestion.py tests\integration\test_documents.py tests\integration\test_postgres_lifecycle.py tests\integration\test_phase9a2_storage_integrity.py -q` | 0 | 72 collected; **71 passed, 1 skipped** (the skip is the opt-in live PostgreSQL reclamation test) |
| Live infra subset | `RUN_LIVE_INFRA_TESTS=1 .\.venv\Scripts\python.exe -m pytest tests\integration\test_phase2_live_infra.py tests\integration\test_phase3_live_services.py tests\integration\test_phase9a2_storage_integrity.py -v` | 0 | **20 passed** (5 + 4 + 11) |
| Alembic isolated upgrade/downgrade/re-upgrade | `.\.venv\Scripts\python.exe -m alembic upgrade head` / `alembic downgrade -1` / `alembic upgrade head` (isolated SQLite file) | 0 | All succeeded; head = `3f7a9c1d2e40` |
| `alembic check` | `.\.venv\Scripts\python.exe -m alembic check` (on migrated isolated DB) | 0 | No new upgrade operations detected |
| Frontend type-check | `npm run type-check` (in `frontend`) | 0 | 0 errors |
| Frontend Vitest | `npm test` (in `frontend`) | 0 | 8 files, 24 tests passed |
| Frontend Vite build | `npm run build` (in `frontend`) | 0 | Success (JS 409.36 kB gzip 93.46 kB; CSS 37.92 kB) |
| Compose dev config | `docker compose -f deployment/docker-compose.yml config --quiet` | 0 | OK (pre-existing warning: obsolete `version` attribute) |
| Compose prod config | `docker compose -f deployment/docker-compose.prod.yml config --quiet` | 0 | OK |
| render.yaml / compose YAML parse | `yaml.safe_load` on `render.yaml`, both compose files | 0 | Valid YAML |

### 13.1 Skipped tests (offline only, unchanged)

The 4 offline skips are the pre-existing opt-in live tests:

1. `tests/integration/test_phase2_live_infra.py::test_live_postgres_connectivity_and_crud_isolation`
2. `tests/integration/test_phase2_live_infra.py::test_live_qdrant_and_fastembed_roundtrip`
3. `tests/integration/test_phase3_live_services.py::test_live_ollama_generation_and_structured_json`
4. `tests/integration/test_phase9a2_storage_integrity.py::test_live_postgres_reference_aware_reclamation`

All four passed in the live run (see section 13, row "Full pytest with live infra").

### 13.2 Warnings observed

- `DeprecationWarning: The anyio.abc.BlockingPortal alias is deprecated` (starlette `TestClient`) — pre-existing, appears in every pytest run.
- `UserWarning: Failed to obtain server version. Unable to check client-server compatibility...` (qdrant client) — appears in live/infrastructure tests that instantiate a Qdrant client.

### 13.3 Test-count delta vs baseline

| Stage | Collected | Passed | Skipped |
| :--- | :--- | :--- | :--- |
| Baseline | 274 | 270 | 4 |
| Phase 9A.3 (offline) | 303 | 299 | 4 |
| Delta | +29 | +29 | 0 (same 4 live-gated skips) |

Per-file counts for the targeted set (section 13, row): `tests/unit/test_rate_limit.py` 11, `tests/integration/test_phase9a3_remediation.py` 25, `tests/integration/test_async_jobs.py` 1, `tests/integration/test_phase9a_hardening.py` 13, `tests/integration/test_ingestion.py` 2, `tests/integration/test_documents.py` 4, `tests/integration/test_postgres_lifecycle.py` 5, `tests/integration/test_phase9a2_storage_integrity.py` 11 (1 skipped offline).

---

## 14. Remaining limitations

1. **True cross-process concurrency for enqueue/retry is enforced by the DB unique constraint and conditional updates, but the tests exercise the sequential/idempotent paths.** A real two-process race would need a dedicated multi-process harness; the design (unique `active_document_id`, atomic claim and retry transitions) is what prevents double dispatch.
2. **Transport-level upload cases (missing/incorrect `Content-Length`, interrupted upload mid-stream) cannot be produced with `TestClient`.** The implementation enforces the limit from the stream (`_read_upload_bounded`), and the parser's temp file is closed even on rejection; these cases are verified by code inspection and the fake chunked-upload unit tests.
3. **In-memory rate limiting is per process.** Multi-replica/multi-worker deployments need a shared limiter (documented in `.env.example`, `render.yaml`). Production runs `--workers 1`.
4. **Refresh-token rotation / HttpOnly cookie flow intentionally remains disabled** (documented decision): the frontend stores only the access token; logout sends no refresh token; refresh tokens are never persisted.
5. **R4-6 (upload dedup non-atomic)** remains: no unique constraint on `(file_hash_sha256, patient_id)`; Phase 9A.2 reference-aware reclamation keeps shared binaries safe.
6. **Vector/BM25 cleanup remains best-effort** (Phase 9A.1 R4-8/R4-10); this phase added SQL revalidation as the authoritative filter.
7. **Queued jobs older than `INGESTION_JOB_STALE_SECONDS` (default 900 s) are failed by recovery even without a lease** (legacy fallback for lease-less rows). A queued job waiting longer than the stale threshold is treated as orphaned.
8. **Disk-only orphan binaries** (crash between file write and metadata commit) are retained; no periodic sweeper was added.
9. **SQLite multi-instance storage sharing is unsupported** (process-local stripe locks); production requires PostgreSQL.

---

## 15. Findings not fixed and why

| Finding | Reason not fixed here |
| :--- | :--- |
| R4-6: upload dedup lacks a DB unique constraint | Phase 9A.2 already makes shared binaries safe via reference-aware reclamation; adding a unique constraint on `(file_hash_sha256, patient_id)` would be a schema change judged unnecessary for this phase (documented decision). |
| R4-8/R4-10: vector/BM25 cleanup best-effort | Addressed by the SQL revalidation (Priority B) as the authoritative filter; physical vector/BM25 cleanup paths were intentionally left unchanged to preserve Phase 9A behavior. |
| Missing/incorrect Content-Length, interrupted upload tests | Not expressible through `TestClient`; enforced via bounded stream read and temp-file close instead. |
| True multi-process enqueue/retry race tests | Would require a multi-process test harness; the DB constraints and atomic conditional updates provide the guarantee. |
| Refresh-token rotation / HttpOnly cookies | Out of scope by earlier decision; documented in section 14. |

---

## 16. Final security assessment

- JWT handling no longer leaks PyJWT internals; token-type enforcement is complete on access-only endpoints; logout revocation is fail-closed; the refresh/logout race is closed via the shared `sid`.
- Retrieval results are validated against SQL before use; deleted, stale, or cross-patient chunks are excluded and fail-closed on SQL errors.
- Client-IP extraction cannot be spoofed from an untrusted peer; production proxy configuration is documented and the Compose production file trusts the Docker network range only.
- Uploads are size-bounded during streaming, oversized uploads are rejected without persisting a document, and download headers cannot be injected via document titles; Unicode filenames are preserved via RFC 5987.
- Job claiming, leasing, heartbeats, stale recovery, retry atomicity, and write-level permissions are now database-backed and cross-process safe by construction.

All required local gates pass (offline suite 299 passed / 4 pre-existing live-gated skips; live suite 303 passed; Ruff clean; MyPy 100 files clean; frontend type-check/Vitest/build clean; Alembic upgrade/downgrade/re-upgrade + `alembic check` clean; Compose configs valid). The system is remediated for the verified findings; production-scale multi-worker/multi-replica behavior still requires a shared limiter and a distributed job queue (documented limitation).

---

## 17. Confirmation of no commit, push, or deployment

- No commit was created (`git log -1` still shows `1018b8c Merge verified Patient360 security and reliability improvements`).
- No files are staged (`git diff --cached` is empty).
- Nothing was pushed.
- Nothing was deployed.
- No existing PDF, database, Docker volume, or backup was deleted.
- No destructive database operation or migration was run against any real database; the Alembic verification used a disposable synthetic SQLite file that was removed afterward.
- All synthetic test data only; no secret values were printed or stored in this phase.

### Final verdict

**FIX VERIFIED**
