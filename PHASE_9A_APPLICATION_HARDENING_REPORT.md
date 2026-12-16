# Patient360 — Phase 9A Application Hardening Report

**Date:** 2026-12-16
**Project Directory:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`
**Scope:** Application-level security and reliability hardening (rate limiting, JWT logout/revocation, background ingestion jobs, document storage safety), regression tests, and full local verification.
**Mode:** Local, non-destructive. No commits, pushes, deployments, external-service modifications, secret exposure, or live Gemini API calls.

---

## 1. Executive Summary

Phase 9A addressed four production-risk areas identified in the Phase 8 audit and added 20 regression tests:

1. **Rate limiting** was added to `/api/v1/auth/login` and `/api/v1/rag/query` using a single shared, thread-safe in-memory sliding-window limiter that reuses the existing OTP limiter architecture. `X-Forwarded-For` is only honored from explicitly trusted proxies.
2. **Server-side JWT revocation** was implemented with a durable `token_revocations` table and `jti` claims. Logout now invalidates the presented access token and, when supplied, the matching refresh token. Revocation is enforced on authenticated requests, token refresh, and the metrics endpoint.
3. **Background ingestion jobs** were hardened against process restarts and duplicate dispatch: stale-job reconciliation on startup/enqueue/retry, a process-local enqueue lock, atomic job claiming, executor-dispatch failure handling, and rollback-before-cleanup in the ingestion pipeline.
4. **Document storage** now uses atomic temp-file writes (`fsync` + `os.replace`), cleans up binaries when metadata persistence fails, maps missing files to `404 FILE_MISSING` and storage faults to `503 STORAGE_UNAVAILABLE`, and purges SQL chunks, vector points, and BM25 entries on deletion.

All local gates pass: Ruff, MyPy, offline pytest (`260 passed, 3 skipped`), opt-in live PostgreSQL/Qdrant/Ollama tests (`9 passed`), frontend type-check, Vitest (`23 passed`), Vite production build, Alembic parity, and Docker Compose config validation. No existing protection was disabled, and no test was skipped or weakened to make the suite pass.

**Verdict: READY FOR NEXT PHASE.**

---

## 2. Initial Git State

| Item | Value |
| :--- | :--- |
| Branch | `main` |
| HEAD | `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` |
| Tracked modifications before Phase 9A | None (`0`) |
| Staged files before Phase 9A | None |
| Untracked files before Phase 9A | 13 prior phase/audit markdown reports |
| Working tree after Phase 9A | 21 modified tracked files, 19 untracked files (13 pre-existing reports + 6 new Phase 9A source/test files) |
| Staged files after Phase 9A | None |
| Commits / pushes created | None |

All 13 pre-existing untracked reports remain untracked and unstaged. The Phase 9A changes are entirely uncommitted.

---

## 3. Phase 8 Findings Addressed

| Phase 8 Finding | Severity | Phase 9A Status |
| :--- | :--- | :--- |
| `slowapi` declared but not applied to `/auth/login` or `/rag/query` | MEDIUM | **Fixed** — consistent per-IP limiter wired to both endpoints. |
| Stateless JWTs; logout did not invalidate tokens | MEDIUM | **Fixed** — DB-backed revocation (`jti`) checked on every authenticated request and refresh. |
| In-process `ThreadPoolExecutor`; interrupted jobs require manual recovery | MEDIUM | **Improved** — startup/enqueue/retry reconciliation, atomic claim, dispatch-failure handling. Process-local by design; distributed queue remains out of scope. |
| Ephemeral PDF storage on Render free tier | HIGH | **Documented** — startup warning added; persistence remains an operator/hosting responsibility (not silently claimed as fixed). |
| Missing-file and storage-fault handling | — | **Fixed** — `404 FILE_MISSING`, `503 STORAGE_UNAVAILABLE`, atomic writes, upload cleanup. |
| Soft-deleted documents could remain retrievable via SQL/BM25 | — | **Fixed** — chunks purged in the delete transaction; retrieval excludes soft-deleted documents. |

---

## 4. Files Changed

### 4.1 Modified (tracked)

| File | Change |
| :--- | :--- |
| `.env.example` | Documented limiter, trusted-proxy, and job-staleness settings. |
| `backend/api/deps.py` | Rejects revoked access tokens in `get_current_user`. |
| `backend/api/v1/auth.py` | Login rate limiting; `/logout` endpoint; refresh-token revocation check; expired-revocation purge. |
| `backend/api/v1/documents.py` | Maps storage `OSError` to `503 STORAGE_UNAVAILABLE`. |
| `backend/api/v1/rag.py` | RAG query rate limiting. |
| `backend/core/config.py` | New bounded settings for rate limits, trusted proxies, and stale-job threshold. |
| `backend/core/exceptions.py` | `Patient360Exception` now supports response headers (`Retry-After`). |
| `backend/core/security.py` | Adds unique `jti` to access and refresh JWTs. |
| `backend/documents/service.py` | Upload storage/metadata failure cleanup; delete purges SQL chunks + vector + BM25; missing-binary logging. |
| `backend/documents/storage.py` | Atomic temp-file writes with `fsync`/`os.replace`; storage-fault mapping. |
| `backend/ingestion/service.py` | Per-document lock striping; rollback-before-cleanup; missing-PDF handling; best-effort audits. |
| `backend/jobs/service.py` | Stale-job recovery, enqueue lock, atomic claim, executor-failure handling, missing-user dead-letter. |
| `backend/main.py` | Storage-mode warning; startup job reconciliation; revoked-token check on metrics. |
| `backend/models/__init__.py` | Registers `TokenRevocation`. |
| `backend/retrieval/service.py` | Excludes soft-deleted documents from retrieval. |
| `backend/schemas/auth.py` | `LogoutRequest` / `LogoutResponse`. |
| `frontend/src/features/auth/AuthContext.tsx` | Best-effort server logout before clearing local token. |
| `frontend/src/services/api.ts` | `api.auth.logout()` client method. |
| `tests/conftest.py` | Disables rate limiting by default for test isolation. |
| `tests/integration/test_neon_postgres_compatibility.py` | Alembic head updated to `9a1b2c3d4e5f`. |
| `tests/unit/test_security.py` | Asserts JWT contains `jti`. |

### 4.2 New (untracked)

| File | Purpose |
| :--- | :--- |
| `backend/core/rate_limit.py` | Shared sliding-window limiter + trusted-proxy client-IP resolution. |
| `backend/auth/revocation.py` | Durable revoke/check/purge service. |
| `backend/models/token_revocation.py` | `token_revocations` ORM model. |
| `alembic/versions/9a1b2c3d4e5f_add_token_revocations_table.py` | Migration (revises `81482697eea8`). |
| `tests/unit/test_rate_limit.py` | 8 limiter/proxy unit tests. |
| `tests/integration/test_phase9a_hardening.py` | 12 end-to-end regression tests. |

---

## 5. Implementation Details

### 5.1 Rate Limiting (`backend/core/rate_limit.py`)

- **Shared instance, no duplicate limiters.** A single module-level `rate_limiter = SlidingWindowRateLimiter()` is used by all call sites, matching the existing OTP limiter design. `slowapi` remains declared but unused (no new dependency, no duplicate architecture).
- **Thread-safe sliding window.** Per-scope dictionaries guarded by a `threading.Lock`; timestamps older than the window are pruned on access. Per-scope key count is bounded (`50_000`) with opportunistic pruning to prevent unbounded memory growth.
- **Consistent 429.** `enforce_rate_limit` raises `Patient360Exception(code="RATE_LIMITED", status_code=429, headers={"Retry-After": ...})`, so all clients receive the same error envelope and retry hint.
- **Trusted proxy handling.** `get_client_ip` ignores `X-Forwarded-For` unless the direct socket peer is in `TRUSTED_PROXY_IPS`. With multiple hops, the right-most untrusted address is selected. Invalid entries fall back to the socket peer. Arbitrary clients cannot forge the header to bypass per-IP limits.
- **Configuration.** `RATE_LIMIT_ENABLED`, `LOGIN_RATE_LIMIT_MAX_REQUESTS` (10/60s default), `RAG_RATE_LIMIT_MAX_REQUESTS` (30/60s default), windows, and `TRUSTED_PROXY_IPS`.
- **Test/dev compatibility.** `tests/conftest.py` sets `RATE_LIMIT_ENABLED=false`; Phase 9A tests re-enable it explicitly to exercise the 429 path.

### 5.2 JWT Logout & Revocation (`backend/auth/revocation.py`, `backend/models/token_revocation.py`)

- **`jti` claims.** `create_access_token` and `create_refresh_token` now include a UUID `jti`.
- **Durable revocation.** `token_revocations` stores `jti` (PK), `subject`, `token_type`, `revoked_at`, and `expires_at` (indexed). Rows outlive process restarts and are shared by every worker on the same database — no Redis or in-memory denylist.
- **`POST /api/v1/auth/logout`.** Requires a valid access token, revokes it, and—when a refresh token is supplied and belongs to the same subject—revokes it too. Expired revocations are purged on each logout, keeping the table bounded.
- **Enforcement points.** `get_current_user` (all authenticated endpoints), `/auth/refresh`, and the `/metrics` admin-token path.
- **Backward compatible.** Legacy tokens without `jti` are treated as not revoked (they simply cannot be individually revoked), so existing sessions are not broken.
- **Audit.** Logout writes a `LOGOUT` audit event with revocation outcomes.

### 5.3 Background Job Reliability (`backend/jobs/service.py`)

- **Stale-job reconciliation.** `recover_stale_jobs` marks `queued`/`processing` jobs failed and unblocks `processing`/`indexing` documents. With `include_all_active=True` (startup), all active jobs are treated as orphaned because the in-process executor cannot survive a restart.
- **Called at startup, on enqueue, and on retry.** This prevents a dead job from permanently blocking a document's "active job" check.
- **Enqueue serialization.** `_enqueue_lock` serializes the duplicate check + insert within the process. (A DB unique constraint would be required for multi-instance atomicity — documented limitation.)
- **Atomic claim.** `_execute_background_job` updates the job to `processing` only when it is still `queued`; a duplicate dispatch is skipped instead of running ingestion twice.
- **Dispatch failure handling.** If the executor rejects a task (`RuntimeError`), the job is marked failed instead of remaining `queued` forever.
- **Missing requesting user.** The job is moved to `dead_letter` with a clear message.
- **Rollback before status update.** The worker rolls back before writing failure state, avoiding a pending-rollback session error.

### 5.4 Ingestion Transaction & Cleanup (`backend/ingestion/service.py`)

- **Per-document locking.** Fixed 256-stripe `RLock` array keyed by SHA-256 of the document ID prevents concurrent ingestions of the same document from interleaving SQL/vector/BM25 writes within a process. `recover_document` is re-entrant over the same lock.
- **Rollback before cleanup.** On failure the session is rolled back before cleanup queries, so a failed commit cannot turn a recoverable cleanup into `recovery_required`.
- **Missing source PDF.** `FileNotFoundError` marks the document `failed`, writes an audit event, and returns `404 FILE_MISSING`.
- **Best-effort audits.** Both success and failure audit writes are wrapped so an audit failure cannot mark a fully indexed document as failed, nor mask the original ingestion error.

### 5.5 Document Storage Safety (`backend/documents/storage.py`, `service.py`)

- **Atomic writes.** PDFs are written to a temp file in the partition directory, `flush` + `fsync`, then `os.replace` onto the target. A crash/disk-full cannot leave a truncated PDF that the download endpoint would serve as intact.
- **Upload cleanup.** If `save_file` raises `OSError`, the API returns `503 STORAGE_UNAVAILABLE` without creating metadata. If the DB commit fails, the already-written binary is deleted and the transaction rolled back.
- **Download errors.** Missing binary → `404 FILE_MISSING`; unreadable storage → `503 STORAGE_UNAVAILABLE`.
- **Deletion.** Soft-deletes the document, deletes its SQL chunks in the same transaction, then best-effort removes the binary, Qdrant points, and BM25 entries. Retrieval excludes soft-deleted documents.
- **Storage mode transparency.** Startup logs an explicit `ephemeral` warning (data lost on restart) or the configured persistent path. Render free-tier persistence is **not** claimed.

---

## 6. Security Improvements

| Area | Before | After |
| :--- | :--- | :--- |
| Password login abuse | Unbounded attempts | Per-IP sliding-window limit, 429 + `Retry-After` |
| RAG/LLM abuse | Unbounded queries | Per-IP sliding-window limit, 429 + `Retry-After` |
| Proxy spoofing | `X-Forwarded-For` not specially handled | Header trusted only from configured proxies/CIDRs |
| Logout | Client-side token removal only | Durable server-side `jti` revocation for access + refresh |
| Revoked-token blast radius | Valid until 30m expiry | Rejected immediately on all authenticated paths |
| Truncated uploads | Direct overwrite could leave partial files | Atomic temp-file + fsync + replace |
| Orphaned binaries | Possible on metadata failure | Explicit cleanup on DB failure |
| Deleted-document leakage | SQL chunks/BM25 could persist | Chunks purged; vector/BM25 cleaned; retrieval filters deletions |
| Auditing | Ingestion/audit coupling could misreport status | Best-effort audits; logout audit added |

---

## 7. Exact Test Results

All commands run from `E:\project\Patient360` with the local `.venv` (Python 3.11.9), unless noted.

| Check | Command | Result |
| :--- | :--- | :--- |
| Backend Ruff | `python -m ruff check backend tests evaluation scripts` | **All checks passed!** |
| Backend MyPy | `python -m mypy backend` | **Success: no issues found in 100 source files** |
| Backend offline pytest | `python -m pytest` | **260 passed, 3 skipped, 2 warnings in 26.49s** |
| New limiter unit tests | `pytest tests/unit/test_rate_limit.py` | **8 passed** |
| New hardening integration tests | `pytest tests/integration/test_phase9a_hardening.py` | **12 passed** |
| Live PostgreSQL (5433) / Qdrant (6333) / Ollama (11434) | `RUN_LIVE_INFRA_TESTS=1 pytest tests/integration/test_phase2_live_infra.py tests/integration/test_phase3_live_services.py -v` | **9 passed in 55.85s** |
| Alembic upgrade | `DATABASE_URL=sqlite:///./test_alembic_phase9a.db alembic upgrade head` | Reached **`9a1b2c3d4e5f (head)`** |
| Alembic parity | `alembic check` | **No new upgrade operations detected.** |
| Docker Compose dev | `docker compose -f deployment/docker-compose.yml config --quiet` | **Exit 0** (obsolete `version` warning only) |
| Docker Compose prod | `docker compose -f deployment/docker-compose.prod.yml config --quiet` | **Exit 0** (unset `GEMINI_API_KEY`/`SECRET_KEY` warnings only) |
| Frontend type-check | `npm run type-check` (`tsc --noEmit`) | **0 errors** |
| Frontend Vitest | `npm run test` (`vitest run`) | **8 files, 23 tests passed in 8.41s** |
| Frontend Vite build | `npm run build` | **Success** — JS `409.36 kB` (gzip `93.46 kB`), CSS `37.92 kB`, `3.73s` |

### 7.1 Skipped tests (expected, unchanged)

The three skipped tests are the opt-in live tests that require `RUN_LIVE_INFRA_TESTS=1`; they were run separately and passed (see above). No test was skipped, weakened, or removed to obtain a green suite.

### 7.2 Test-count delta

| Stage | Passed | Skipped | Collected |
| :--- | :--- | :--- | :--- |
| Phase 8 baseline (`1018b8c`) | 240 | 3 | 243 |
| Phase 9A | 260 | 3 | 263 |
| Delta | **+20** | 0 | **+20** |

---

## 8. Remaining Blockers (External / Out of Scope)

These are **not** application-code defects and were intentionally not modified in Phase 9A:

| Severity | Blocker | Status |
| :--- | :--- | :--- |
| CRITICAL | Neon PostgreSQL, Qdrant Cloud, and live Gemini connectivity unverified | **Not tested** (external; local equivalents passed). |
| CRITICAL | Production secrets and `CORS_ORIGINS` must be provisioned in Render/Vercel | **Operator action required.** |
| HIGH | Render free-tier ephemeral PDF storage | **Documented, not fixed** — requires a persistent disk or Docker deployment. |
| HIGH | OTP login disabled in production (no email provider) | **Unchanged** — returns `503 OTP_UNAVAILABLE`. |
| HIGH | OCR unavailable on Render native Python runtime | **Unchanged** — requires Docker runtime with Tesseract. |
| MEDIUM | Hardcoded Render URL in `frontend/vercel.json` | **Unchanged** — must match the deployed service name. |
| MEDIUM | Multi-worker/multi-instance scaling of limiter and job executor | **Documented limitation** — production runs `--workers 1`. |

Deployment was not performed, by instruction.

---

## 9. Limitations

1. **In-memory rate limiting is per process.** Counters are not shared across worker processes or replicas. The app is deployed with `--workers 1`, so this is consistent today; a shared limiter or API gateway is required for horizontal scaling. Documented in `.env.example` and module docstrings.
2. **In-process job executor.** `ThreadPoolExecutor` does not survive a restart and cannot coordinate across instances. Startup reconciliation marks active jobs failed; it does not automatically re-run them. Operators use `/retry` or `/recover`. A distributed queue (e.g., Celery/RQ) is the eventual fix and was out of scope.
3. **Startup reconciliation is intentionally aggressive.** With multiple worker processes, a second process's startup could mark a job owned by another process failed. This is safe only under the current single-worker deployment.
4. **Enqueue idempotency is process-local.** `_enqueue_lock` prevents duplicate active jobs within one process; a DB-level unique constraint is needed for cross-instance guarantees.
5. **Revocation table growth.** Rows are purged on logout once expired; a scheduled purge would be more robust under heavy logout traffic.
6. **Persistent storage is not proven.** The code warns on `ephemeral` mode but cannot guarantee durability; that depends on the hosting volume.
7. **Docker image build/runtime smoke test not run.** The daemon is available and both compose files validate, but a full image build and container run were not part of Phase 9A's required gates.

---

## 10. Recommended Next Phase

1. **Phase 9B / Deployment verification:** provision Neon/Qdrant Cloud/Gemini credentials, deploy Render + Vercel, and verify `GET /api/v1/health/ready` returns `200 HEALTHY`.
2. **Persistent storage:** attach a Render persistent disk (`STORAGE_MODE=persistent`) or deploy via Docker Compose with a durable volume.
3. **Transactional email** for OTP, or formally retire OTP in production.
4. **Docker runtime** for the backend if scanned-PDF OCR is required (Tesseract).
5. **Update `frontend/vercel.json`** to match the final Render service URL.
6. **Scaling groundwork:** shared rate-limit backend and a distributed job queue before running more than one worker/instance.
7. **Observability:** emit metrics/alerts for rate-limit rejections and stale-job recoveries.

---

## 11. Final Verdict

### **READY FOR NEXT PHASE**

Phase 9A is complete: all four application-hardening workstreams are implemented, 20 regression tests were added, and every required local gate passes (Ruff, MyPy, offline pytest, live PostgreSQL/Qdrant/Ollama tests, frontend type-check/Vitest/build, Alembic parity, and Docker Compose validation). Remaining items are external infrastructure and hosting configuration, explicitly deferred to the next phase. No commits, pushes, deployments, or secret exposures were performed, and all pre-existing untracked phase reports were preserved.
