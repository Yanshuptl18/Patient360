# Patient360 — Phase 9A.1 Post-Implementation Security Review

**Date:** 2026-12-16
**Project Directory:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`
**Review Mode:** Read-only source inspection, Git diff review, and non-destructive tests. No source code was modified, no migrations were run against any existing database, and nothing was staged, committed, pushed, or deployed.

---

## 1. Executive Summary

Phase 9A's four hardening workstreams are largely implemented correctly: JWT revocation is durable and enforced on all protected request paths; rate limiting is shared, thread-safe, applied to login and RAG, and returns a consistent `429` with `Retry-After`; background-job recovery and atomic claiming work within a single process; and document writes are atomic with path-traversal protection.

The review found **one CRITICAL issue**, several WARNINGs, and no test-weakening. The critical issue is in the document deletion path: uploaded PDFs are stored in a global content-addressed path (`{sha256[:2]}/{sha256}.pdf`), while document rows are deduplicated only per patient and `file_path` is not unique. Two documents (including documents belonging to different patients) can therefore share one physical binary, and deleting either document unlinks the shared binary, breaking the other document. This was reproduced empirically (`rows=2 same_path=True`; after one delete `exists_after_one_delete=False rows_still=2`).

This issue predates Phase 9A (content-addressed storage and unlink already existed), but Phase 9A's deletion changes are part of the reviewed surface and the review explicitly asks whether cleanup can delete another document. Because the issue enables cross-tenant document loss, the final verdict is **BLOCKED** until it is fixed. The Phase 9A code changes themselves are otherwise sound and can be approved once this storage defect is remediated.

---

## 2. Git Safety & Final State

| Item | Value |
| :--- | :--- |
| Branch | `main` |
| HEAD | `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` |
| Staged files | `0` |
| Modified tracked files | `21` (the Phase 9A working-tree changes) |
| Untracked files | 13 pre-existing phase reports + `PHASE_9A_APPLICATION_HARDENING_REPORT.md` + 6 Phase 9A source/test files + this review report |
| Commits / pushes / deployments | None |
| Source code modified by this review | **None** (only this report was added) |

All pre-existing untracked phase reports were preserved. No `reset`, `stash`, `clean`, `checkout`, or discard was performed.

Exact status at review time (before adding this report):

```text
 M .env.example
 M backend/api/deps.py
 M backend/api/v1/auth.py
 M backend/api/v1/documents.py
 M backend/api/v1/rag.py
 M backend/core/config.py
 M backend/core/exceptions.py
 M backend/core/security.py
 M backend/documents/service.py
 M backend/documents/storage.py
 M backend/ingestion/service.py
 M backend/jobs/service.py
 M backend/main.py
 M backend/models/__init__.py
 M backend/retrieval/service.py
 M backend/schemas/auth.py
 M frontend/src/features/auth/AuthContext.tsx
 M frontend/src/services/api.ts
 M tests/conftest.py
 M tests/integration/test_neon_postgres_compatibility.py
 M tests/unit/test_security.py
?? GIT_INTEGRATION_PLAN.md
?? PHASE_0_AUDIT_REPORT.md
?? PHASE_1_SECURITY_REPORT.md
?? PHASE_2_INFRASTRUCTURE_REPORT.md
?? PHASE_3_1_RELIABILITY_REPORT.md
?? PHASE_3_BACKEND_RAG_AGENT_REPORT.md
?? PHASE_4_FRONTEND_REPORT.md
?? PHASE_5_1_REMEDIATION_REPORT.md
?? PHASE_5_PRODUCTION_READINESS_REPORT.md
?? PHASE_6_1_FINAL_PRE_INTEGRATION_REPORT.md
?? PHASE_6_GIT_RELEASE_AUDIT_REPORT.md
?? PHASE_8_PRODUCTION_READINESS_AUDIT.md
?? PHASE_9A_APPLICATION_HARDENING_REPORT.md
?? RELEASE_CHANGE_INVENTORY.md
?? alembic/versions/9a1b2c3d4e5f_add_token_revocations_table.py
?? backend/auth/revocation.py
?? backend/core/rate_limit.py
?? backend/models/token_revocation.py
?? tests/integration/test_phase9a_hardening.py
?? tests/unit/test_rate_limit.py
```

---

## 3. Findings Summary

| ID | Severity | Finding |
| :--- | :--- | :--- |
| R4-5 | **CRITICAL** | Content-addressed PDF path is shared across documents/patients; deleting one document unlinks another document's binary. |
| R4-6 | WARNING | Upload deduplication is non-atomic and has no DB uniqueness; concurrent/repeated uploads can create duplicate rows sharing one binary. |
| R4-8 | WARNING | Vector/BM25 cleanup is best-effort; deleted content can remain retrievable via RAG if Qdrant/BM25 cleanup fails. |
| R4-10 | WARNING | BM25 index is only re-synced when empty; a stale non-empty index can persist after failed cleanup. |
| R4-14 | WARNING | `patient_id=None` documents bypass patient authorization for read/delete by any authenticated user. |
| R4-11 | WARNING | Upload reads the entire file into memory before the size limit is enforced. |
| R4-12 | WARNING | `Content-Disposition` uses unescaped document title. |
| R1-5 | WARNING | Logout revocation write fails open if the database is unavailable (verification still fails closed). |
| R1-6 | WARNING | Concurrent refresh/logout race can mint an access token that survives logout. |
| R1-7 | WARNING | Frontend logout never sends/stores the refresh token, so the real client flow does not revoke it. |
| R1-8 | WARNING | Legacy tokens without `jti` cannot be revoked (short transition window). |
| R1-9 | WARNING | Refresh tokens are not rotated; replay is possible until expiry. |
| R1-12 | WARNING | Expired revocation rows are purged only on logout. |
| R1-10 | WARNING | `/metrics` accepts a refresh token because `expected_type` is not checked. |
| R2-5 | WARNING | `TRUSTED_PROXY_IPS` is unset in `render.yaml`/Compose; behind a proxy all clients share one rate-limit bucket. |
| R2-3 | WARNING | Memory bound is `keys × limit`; high configured limits can consume significant memory. |
| R2-8 | WARNING | Per-IP-only limiting does not address distributed or account-targeted attacks; 429s are not audited. |
| R3-3 | WARNING | Duplicate-dispatch prevention is process-local only. |
| R3-4 | WARNING | Startup recovery marks all active jobs failed; risky with multiple workers/rolling deploys. |
| R3-5 | WARNING | No periodic sweeper; jobs can remain stuck without a restart or manual retry. |
| R3-6 | WARNING | A long-running job (> stale threshold) can be marked failed and duplicated while still running. |
| R3-10 | WARNING | Ingest/recover/async/retry endpoints require only read permission, not write/reviewer role. |
| R3-12 | WARNING | No ingestion timeout; a hung pipeline holds the document lock and leaves the job `processing`. |
| R5-6 | WARNING | PostgreSQL migration was not executed/generated in this review; only SQLite execution + manual PG review. |
| R6-1 | WARNING | Phase 9A report's test split is inaccurate (claims 8+12; actual 7+13; total 20 is correct). |
| R6-2 | WARNING | Phase 9A report overstates that retrieval excludes soft-deleted documents; dense results are not SQL-revalidated. |

All other reviewed items are **PASS** (see detailed sections).

---

## 4. Review 1 — JWT Revocation

### R1-1 PASS — `jti` generation and uniqueness
- `backend/core/security.py:42` and `:64` add `"jti": str(uuid.uuid4())` to access and refresh tokens.
- `backend/models/token_revocation.py:16` uses `jti` as the primary key, enforcing uniqueness.
- `tests/unit/test_security.py` asserts `payload["jti"]`.

### R1-2 PASS — Access token revocation enforcement
- `backend/api/deps.py:45-47` checks `is_token_revoked(db, payload.get("jti"))` in `get_current_user`.
- All protected routers use `Depends(get_current_user)` (verified by grep: no other `decode_token` call sites except refresh/logout/metrics).
- `backend/main.py:154-158` checks revocation on the `/metrics` admin-JWT path.

### R1-3 PASS — Refresh token revocation on logout
- `backend/api/v1/auth.py:347-354` revokes the supplied refresh token when its `sub` matches the access token's `sub`.
- `backend/api/v1/auth.py:309-311` rejects a revoked refresh token on `/auth/refresh`.

### R1-4 PASS — Model and migration
- `backend/models/token_revocation.py` defines `jti` (PK), `subject` (indexed), `token_type`, `revoked_at`, `expires_at` (indexed).
- `alembic/versions/9a1b2c3d4e5f_add_token_revocations_table.py` creates the same columns/indexes and correctly sets `down_revision = '81482697eea8'`.
- `alembic check` reports **“No new upgrade operations detected.”**
- `alembic heads` reports a single head: `9a1b2c3d4e5f`.

### R1-5 WARNING — Logout persistence fails open when the DB is unavailable
**Location:** `backend/auth/revocation.py:50-56`, `backend/api/v1/auth.py:344-357`

**Evidence:** With a session bound to an unreachable PostgreSQL endpoint:
```text
is_token_revoked raised OperationalError => verification fails closed
revoke_token_payload raised OperationalError => logout revocation write fails (not persisted)
```
- Verification (`is_token_revoked`) has no exception swallowing, so a DB outage rejects access rather than allowing it — **fail-closed, good**.
- Logout calls `revoke_token_payload`, which `db.commit()`s without retry or fallback. If the DB is down at logout, the request fails and no revocation row is written. Once the DB recovers, the not-yet-expired token is valid again. This is a residual fail-open for revocation persistence.

**Recommendation:** Treat logout as best-effort and surface a clear `503` while keeping the client-side discard, or add a short retry/outbox. Do not claim logout is durable during a DB outage.

### R1-6 WARNING — Concurrent refresh/logout race
**Location:** `backend/api/v1/auth.py:309-329`, `backend/auth/revocation.py`

`/auth/refresh` checks revocation and then mints a new access token. A refresh that reads the revocation table just before a logout commit can issue a new access token (new `jti`) that is not revoked. That token remains valid for up to `ACCESS_TOKEN_EXPIRE_MINUTES` (default 30). There is no session identifier binding access/refresh tokens together.

**Recommendation:** Bind tokens to a server-side session ID and revoke the session, or add short access-token TTLs plus refresh-token rotation/reuse detection.

### R1-7 WARNING — Frontend logout does not revoke the refresh token
**Location:** `frontend/src/features/auth/AuthContext.tsx:150-162`, `frontend/src/services/api.ts:230-235`

The frontend stores only `patient360_access_token`; it never stores or sends `refresh_token`. `api.auth.logout()` sends `{}`, so the backend revokes only the access token. A captured refresh token remains valid for its full lifetime. The backend capability exists (`LogoutRequest.refresh_token`), but the real client flow does not use it.

**Recommendation:** Either send the refresh token on logout (store it securely, not in `localStorage` if avoidable) or shorten refresh lifetime and add rotation. Update the Phase 9A report's “logout invalidates refresh token” claim accordingly.

### R1-8 WARNING — Legacy tokens without `jti` cannot be revoked
**Location:** `backend/auth/revocation.py:27-29`, `backend/api/deps.py:46`

Tokens issued before this deployment have no `jti`; `is_token_revoked` returns `False` and `revoke_token_payload` returns `False`. They remain valid until their natural expiry (≤30 min for access tokens). Low risk, but the transition window should be documented.

### R1-9 WARNING — No refresh-token rotation or reuse detection
**Location:** `backend/api/v1/auth.py:303-329`

`/auth/refresh` returns the same refresh token (`refresh_in.refresh_token`). A stolen refresh token can be replayed until expiry, and concurrent refreshes all succeed.

### R1-10 WARNING — `/metrics` accepts refresh tokens
**Location:** `backend/main.py:150`

`decode_token(token)` is called without `expected_type`, so a refresh token with an admin role is accepted as a metrics credential. Revocation still applies, and metrics is read-only, but token-type confusion is avoidable. **Recommendation:** pass `expected_type="access"`.

### R1-11 PASS — Cleanup and duplicate-logout idempotency
**Evidence (in-memory SQLite):**
```text
purged= 1
check_before= False
revoke_1= True
check_after= True
revoke_2_duplicate= False
```
`purge_expired_revocations` deletes expired rows; duplicate logout is handled via `IntegrityError` rollback.

### R1-12 WARNING — Expired rows are only purged on logout
`purge_expired_revocations` is called only from `/auth/logout` (`backend/api/v1/auth.py:357`). Users who never log out leave expired rows until another logout occurs. The table is bounded by token expiry eventually but can grow in the interim. **Recommendation:** add a periodic purge or purge opportunistically on login/refresh.

### R1-13 PASS — Logout requires authentication
`test_logout_requires_authentication` asserts `401` without a token; `get_current_user` is a dependency on the route.

### R1-14 Note — Per-request revocation lookup
`get_current_user` adds one indexed DB query per authenticated request. Acceptable for current scale; monitor latency if traffic grows.

---

## 5. Review 2 — Rate Limiting

### R2-1 PASS — Sliding-window correctness
**Location:** `backend/core/rate_limit.py:43-72`
- First `limit` requests are allowed; the next is rejected.
- `retry_after` is computed from the oldest timestamp in the window.
- Independent keys are isolated.
- Covered by `tests/unit/test_rate_limit.py` (7 tests) and both 429 integration tests.

### R2-2 PASS — Thread safety
All bucket mutations occur under `self._lock` (`backend/core/rate_limit.py:59-72`). Lists are replaced, not mutated in place, so readers holding references remain consistent.

### R2-3 WARNING — Memory bound is keys × limit
`_MAX_TRACKED_KEYS_PER_SCOPE = 50_000` and each key stores up to `limit` timestamps. With the configurable upper bound `limit ≤ 100_000`, worst-case memory can be very large. Defaults (10 login, 30 RAG) are safe. Pruning runs while holding the lock and only when the key count exceeds the cap. **Recommendation:** cap per-key history or use a coarser window/counter at high limits.

### R2-4 PASS — Trusted proxy and spoofing handling
**Location:** `backend/core/rate_limit.py:110-138`
- `X-Forwarded-For` is ignored unless the direct socket peer is in `TRUSTED_PROXY_IPS`.
- With multiple hops, the right-most untrusted address is selected.
- Invalid entries fall back to the socket peer.
- Tests cover: no trusted proxy, untrusted peer, trusted proxy chain, and invalid header.

### R2-5 WARNING — Proxy not configured in production manifests
**Location:** `render.yaml`, `deployment/nginx/nginx.conf`, `.env.example`

`TRUSTED_PROXY_IPS` is documented in `.env.example` but is **not set** in `render.yaml` or the Compose/nginx configuration. Behind Render/nginx, the app sees the proxy as the socket peer. With the default empty `TRUSTED_PROXY_IPS`, every user shares one bucket: 10 login attempts/min and 30 RAG queries/min **globally**. A small number of users can lock out everyone (availability/DoS), and per-IP limiting is ineffective.

**Recommendation:** Set `TRUSTED_PROXY_IPS` to the platform proxy ranges (or wire the nginx container subnet) and verify the resolved client IP in staging. Consider composite keys (IP + account) for login.

### R2-6 PASS — Limits are actually applied
- `backend/api/v1/auth.py:256-261` applies `auth:login` before authentication.
- `backend/api/v1/rag.py:37-42` applies `rag:query` before authorization/retrieval.
- Integration tests assert `429`/`RATE_LIMITED` on both routes.

### R2-7 PASS — Consistent 429 and `Retry-After`
`backend/core/rate_limit.py:158-163` raises `Patient360Exception(status_code=429, headers={"Retry-After": ...})`; `backend/core/exceptions.py:97-108` forwards headers to `JSONResponse`. Tests assert `int(Retry-After) >= 1`.

### R2-8 WARNING — Per-IP only; no per-account limit or 429 audit
Login limiting is keyed solely on client IP. Distributed credential stuffing and account-targeted attacks are not slowed. 429 responses are not audit-logged. **Recommendation:** add per-email counters and audit/alert on repeated 429s.

### R2-9 WARNING — In-memory, per-process state
Counters are not shared across workers/replicas and reset on restart. Production runs `--workers 1`, so this is consistent today, but horizontal scaling requires a shared limiter. Documented in the module and `.env.example`.

### R2-10 PASS — Test isolation is not production weakening
`tests/conftest.py` sets `RATE_LIMIT_ENABLED=false` for existing tests; the Phase 9A tests explicitly re-enable it via `monkeypatch`. Production default remains `True`. Note: the full suite therefore does not exercise limiting outside those targeted tests.

---

## 6. Review 3 — Background Jobs

### R3-1 PASS — Startup recovery
**Location:** `backend/main.py:48-58`, `backend/jobs/service.py:31-90`
- `recover_stale_jobs(..., include_all_active=True)` runs in the lifespan and marks interrupted `queued`/`processing` jobs failed, unblocking documents.
- Best-effort: a DB error is logged and does not block startup.
- Covered by `test_startup_recovery_reconciles_all_active_jobs`.

### R3-2 PASS — Atomic claim and duplicate dispatch prevention
**Location:** `backend/jobs/service.py:175-192`
- The job is updated to `processing` only when `status == "queued"`; a second dispatch sees `rowcount == 0` and returns.
- Covered by `test_duplicate_worker_dispatch_executes_ingestion_once` (`attempts == 1`, one pipeline call).

### R3-3 WARNING — Duplicate prevention is process-local
`_enqueue_lock` and the atomic claim are process-local; the DB `UPDATE` provides some cross-process protection for the claim, but the duplicate-check + insert is not atomic across instances (no unique constraint on active jobs). Production uses `--workers 1`; horizontal scaling risks duplicate jobs.

### R3-4 WARNING — Startup recovery is aggressive
`include_all_active=True` marks **all** active jobs failed. With multiple workers or a rolling deploy, one starting process can mark a job that another live process is executing. The worker will later overwrite the status to `completed`, but the document/state churn is undesirable.

### R3-5 WARNING — No periodic sweeper; possible permanently stuck jobs
**Location:** `backend/jobs/service.py:31-90`

Recovery runs only at startup, enqueue, and retry. If the process stays up and a job is lost (for example, the executor accepted it but the thread never ran, or ingestion hangs), the job can remain `queued`/`processing` indefinitely unless an operator calls retry or a new enqueue/recover occurs. **Recommendation:** add a periodic reconciliation loop and a per-job timeout.

### R3-6 WARNING — Long-running job can be duplicated
`enqueue_ingestion_job` and `retry_ingestion_job` call `recover_stale_jobs` with the 900-second threshold. An ingestion that legitimately exceeds 900 seconds can be marked failed while still running; a new job is then created. The per-document lock serializes execution, but the original worker later overwrites the job to `completed`, and duplicate work occurs. **Recommendation:** refresh `updated_at` as a heartbeat during long ingestion or use a lease/heartbeat model.

### R3-7 PASS — Transaction rollback before failure update
`backend/jobs/service.py:208-222` rolls back before reselecting and updating the job, avoiding a pending-rollback session error. `backend/ingestion/service.py:225-285` also rolls back before cleanup and status updates.

### R3-8 PASS — Dead-letter behavior
- Max attempts → `dead_letter` (`backend/jobs/service.py:215-218`).
- Missing requesting user → `dead_letter` with a clear message (`:168-175`).
- Failed executor dispatch → `failed` (`:140-148`, `:260-267`).

### R3-9 WARNING/LOW — Retry does not reset attempts
`retry_ingestion_job` sets `status="queued"` but leaves `attempts` unchanged (`backend/jobs/service.py:254-257`). After a dead-letter, a retry gives one more attempt and then dead-letters again. This may be intended, but the semantics should be documented or `attempts` reset for an explicit operator retry.

### R3-10 WARNING — Write operations require only read permission
**Location:** `backend/api/v1/documents.py:169-229`, `backend/documents/service.py:116-127`

`trigger_document_ingestion`, `trigger_document_recovery`, `trigger_document_ingestion_async`, and `retry_failed_ingestion_job` depend on `get_current_user`; the underlying `get_document` enforces only `min_permission="read"`. A read-only user can trigger ingestion/retry/recovery (write side effects). Upload and delete correctly enforce `min_permission="write"`. Pre-existing, but relevant to job authorization.

**Recommendation:** require `min_permission="write"` (and/or a reviewer/admin role) for ingestion and retry endpoints.

### R3-11 PASS — Concurrent ingestion within a process
`backend/ingestion/service.py:27-36` uses 256 `RLock` stripes keyed by SHA-256 of the document ID; `ingest_document` and `recover_document` acquire the same lock (re-entrant for recover). This prevents interleaved SQL/Qdrant/BM25 writes in one process.

### R3-12 WARNING — No ingestion timeout
A hung PyMuPDF/Qdrant/LLM call holds the stripe lock and leaves the job `processing`. Combined with R3-5, this can block the document until restart/manual retry.

### R3-13 PASS — Best-effort audits and rollback
- `_audit_ingestion_failure` and the success audit are wrapped so audit failures do not misreport ingestion status (`backend/ingestion/service.py:44-60`, `:195-214`).
- Failure path rolls back before cleanup (`:241-279`).

---

## 7. Review 4 — Document Storage

### R4-1 PASS — Atomic writes
**Location:** `backend/documents/storage.py:35-71`
`tempfile.mkstemp` in the target partition → write → `flush` → `fsync` → `os.replace`. On exception, the temp file is unlinked. Covered by `test_storage_save_is_atomic_and_cleans_temporary_files`.

### R4-2 PASS — Path traversal protection
**Location:** `backend/documents/storage.py:40-41`, `:73-78`
- `file_hash` must match `[0-9a-f]{64}`.
- `get_absolute_path` resolves the path and rejects it if it equals or escapes `base_dir` (`is_relative_to`).
- Absolute paths and `..` are therefore rejected. No user-controlled path is passed to the storage layer (the DB stores server-generated relative paths).

### R4-3 PASS — File permissions
`mkstemp` creates the temporary file with restrictive permissions (0600 on POSIX), and `os.replace` preserves them for the final PDF. This is stricter than the previous `write_bytes` behavior.

### R4-4 PASS — Partial-failure handling
- `save_file` failure → `503 STORAGE_UNAVAILABLE` before metadata creation (`backend/documents/service.py:63-72`).
- Metadata commit failure → rollback + binary deletion (`:88-96`).
- Missing binary on download → `404 FILE_MISSING`; other `OSError` → `503 STORAGE_UNAVAILABLE` (`backend/api/v1/documents.py:135-148`).
- Missing binary during ingestion → document `failed` + `404 FILE_MISSING` (`backend/ingestion/service.py:225-246`).

### R4-5 **CRITICAL — Shared content-addressed binary can be deleted by another document**
**Locations:**
- `backend/documents/storage.py:43-46` — path is `{file_hash[:2]}/{file_hash}.pdf`, with no patient/document component.
- `backend/documents/service.py:49-61` — duplicate detection is scoped to `Document.patient_id == patient_id`.
- `backend/models/document.py:30-31` — `file_path` and `file_hash_sha256` are indexed but **not unique**.
- `backend/documents/service.py:169` — `delete_document` unlinks `doc.file_path` unconditionally.

**Evidence (in-memory SQLite + temp filesystem, no source changes):**

Storage/model-level probe:
```text
rows= 2 same_path= True exists_before= True
exists_after_one_delete= False rows_still= 2
```

Real `upload_document` service, two different patients, identical bytes:
```text
patient1_doc= 133b5c77-450e-4d84-9f58-80f0c534b2cc patient2_doc= 90342b2b-a1c1-4ace-b08c-dabebc587124
dup_flags= False False
same_file_path= True path= 2a/2ab94463e399ce58a21df28c88b429dd6c64637faadd1de7d8d44f10e4132415.pdf
binary_exists= True
after_delete_of_patient1_doc_binary_exists= False
patient2_doc_still_active= 1
```

Two `Document` rows for different patients reference the same `file_path`. Deleting patient 1's document removes the shared PDF while patient 2's document remains active and non-deleted.

**Impact:** A user with write access to patient A can upload a PDF whose content matches a document belonging to patient B (common templates, discharge summaries, guideline PDFs, blank forms). Deleting the patient-A document unlinks the binary used by patient B. Patient B's download then returns `404 FILE_MISSING` and re-ingestion fails. This is cross-tenant document loss/availability, reproducible without access to patient B.

This defect predates Phase 9A, but it is in the reviewed deletion path and Phase 9A's chunk/BM25 cleanup makes deletion more destructive in effect. The Phase 9A report did not mention it.

**Recommendation (do not implement in this review):**
1. Before unlinking, check for other non-deleted `Document` rows with the same `file_path`; only unlink when no references remain (reference counting), **or**
2. Store binaries under per-document paths (e.g., `{document_id}/{hash}.pdf`) and keep dedup metadata separate, **or**
3. Introduce a `document_blobs` table with a foreign-key/reference count and unique `file_hash_sha256`, then delete blobs only when unreferenced.
4. Add a regression test: two documents/patients with identical bytes; delete one; the other's download and ingestion still succeed.

### R4-6 WARNING — Upload dedup is non-atomic
The duplicate query + insert is not protected by a unique constraint on `(file_hash_sha256, patient_id)` or a lock. Concurrent uploads of the same file for the same patient can both pass the check and insert duplicate rows (sharing the same binary path), compounding R4-5. **Recommendation:** add a unique constraint (and handle `IntegrityError` as “duplicate”) or serialize uploads per hash.

### R4-7 PASS — Soft deletion and SQL chunk purge
- `doc.is_deleted = True` and `DocumentChunk` deletion occur in one transaction (`backend/documents/service.py:161-165`).
- `get_document` and list queries filter `is_deleted=False`.
- `tests/integration/test_phase9a_hardening.py` asserts chunks are gone and BM25 entries removed.

### R4-8 WARNING — Best-effort vector/BM25 cleanup can leave deleted content retrievable
**Locations:** `backend/documents/service.py:171-179`, `backend/retrieval/service.py:94-105`, `backend/vector/store.py:266-279`

Qdrant and BM25 cleanup errors are logged but swallowed. RAG retrieval uses dense/BM25 results directly (`backend/rag/service.py:63-116`) and does not revalidate chunk IDs against `Document.is_deleted=False` in SQL. If Qdrant deletion fails, a soft-deleted document's content can still be retrieved and cited for that patient. This is same-patient data retention, not cross-patient leakage, but it violates the deletion expectation.

**Recommendation:** filter retrieved chunk IDs through SQL (`DocumentChunk` join `Document` with `is_deleted=False`) before prompt assembly, and/or make vector deletion retryable (outbox/queue).

### R4-9 PASS — Vector/BM25 deletion is correctly scoped
- Qdrant: `delete_document_chunks(document_id)` filters by `document_id` (`backend/vector/store.py:266-279`); document IDs are UUID primary keys.
- BM25: `delete_document_chunks(patient_id, document_id)` is scoped to the patient's index and the document (`backend/retrieval/bm25.py:187-190`).
- No path was found where deleting one document deletes another document's vectors.

### R4-10 WARNING — Stale BM25 index is not re-synced
`sync_patient_bm25_from_db` runs only when `bm25_index.total_docs == 0` (`backend/retrieval/service.py:90-92`). If cleanup fails and the index is non-empty, deleted entries persist across queries. A restart clears the index and the next query rehydrates from SQL (which excludes deleted docs), but no in-process resync occurs. **Recommendation:** periodically rebuild or mark dirty on deletion.

### R4-11 WARNING — Upload is read into memory before size validation
**Location:** `backend/api/v1/documents.py:57`, `backend/documents/validator.py:26-32`

`await file.read()` loads the entire upload before `validate_pdf_file` checks `MAX_UPLOAD_SIZE_MB`. A large upload can exhaust memory/disk (Starlette spools large uploads to a temporary file, but `read()` pulls it all into RAM). **Recommendation:** enforce `Content-Length`/streaming limits before reading, or read in bounded chunks.

### R4-12 WARNING/LOW — Unescaped filename in `Content-Disposition`
**Location:** `backend/api/v1/documents.py:150-153`

`f'inline; filename="{doc.title}"'` does not escape quotes/CR/LF. A crafted title could produce a malformed header (likely a 500 from the ASGI server) or inconsistent download naming. **Recommendation:** use a sanitized ASCII filename plus RFC 5987 `filename*`.

### R4-13 WARNING/LOW — No directory fsync after rename
`os.replace` is atomic, but without `fsync` on the parent directory, a power loss immediately after rename can lose the directory entry. Low probability; note for durability.

### R4-14 WARNING — `patient_id=None` documents bypass patient authorization
**Location:** `backend/documents/service.py:44-47`, `:122-127`, `:158`

For documents with no patient link, the patient access check is skipped. Any authenticated user who knows/guesses a document ID can read, download, ingest, or delete such a document. Upload also permits `patient_id=None` (`backend/api/v1/documents.py:44`). Pre-existing, but relevant to storage cleanup. **Recommendation:** require a patient link for clinical documents, or enforce an owner/facility check for unlinked documents.

### R4-15 PASS — Storage mode transparency
`backend/main.py:28-38` logs an explicit warning for `STORAGE_MODE=ephemeral` and the configured path for persistent mode. No claim of Render free-tier persistence.

---

## 8. Review 5 — Migration Safety

### R5-1 PASS — Correct revision chain
- `down_revision = '81482697eea8'` (the prior head).
- `alembic heads` → `9a1b2c3d4e5f (head)` (single head).
- No branch labels or dependency ambiguity.

### R5-2 PASS — SQLite test compatibility
Executed on a throwaway SQLite file:
```text
upgrade head   -> 81482697eea8 -> 9a1b2c3d4e5f
downgrade -1   -> 81482697eea8
upgrade head   -> 9a1b2c3d4e5f
alembic check  -> No new upgrade operations detected.
```

### R5-3 PASS — PostgreSQL compatibility (manual review)
- `sa.String(length=36)` for `jti`/`subject` maps to `VARCHAR(36)` in PostgreSQL.
- `sa.DateTime(timezone=True)` maps to `TIMESTAMP WITH TIME ZONE`.
- String primary key + two non-unique indexes are valid PostgreSQL DDL.
- No PostgreSQL-specific types or functions are used.
- **Not executed against PostgreSQL** in this review to avoid modifying an existing database.

### R5-4 PASS — Downgrade safety
`downgrade()` drops `ix_token_revocations_expires_at`, then `ix_token_revocations_subject`, then the table. The order is correct and the migration is additive. Tested successfully on SQLite.

### R5-5 PASS — Metadata parity
`alembic check` reports no pending operations; the model (`jti` PK, indexed `subject`/`expires_at`, non-null columns) matches the migration. `revoked_at` uses a Python-side default in both places (no server default drift).

### R5-6 WARNING — PostgreSQL execution not verified
The project's `alembic/env.py` imports `backend.core.database`, which eagerly creates and tests a real engine at import time. `alembic upgrade --sql` (offline mode) therefore fails without a reachable DB; the attempt against a fake PostgreSQL URL raised `OperationalError` before DDL generation. PostgreSQL DDL was reviewed manually, but staging should run `alembic upgrade head` against a disposable PostgreSQL database before deployment.

---

## 9. Phase 9A Report Accuracy

### R6-1 WARNING — Test-count split is wrong
`PHASE_9A_APPLICATION_HARDENING_REPORT.md` claims “8 limiter unit tests” and “12 end-to-end regression tests”. Actual counts:
- `tests/unit/test_rate_limit.py`: **7** tests.
- `tests/integration/test_phase9a_hardening.py`: **13** tests.
- Total **20** (the report's total and the 240→260 delta are correct).

### R6-2 WARNING — “Retrieval excludes soft-deleted documents” is only partially true
`backend/retrieval/service.py:45` filters soft-deleted documents when warming BM25 from SQL, but dense Qdrant results (`:95-99`) and an already-populated BM25 index are used directly in `backend/rag/service.py:63` without SQL revalidation. If cleanup fails (R4-8), deleted content can still be retrieved. The report should qualify this claim.

### R6-3 WARNING — “Logout invalidates refresh token” is API-only
The API supports it (`LogoutRequest.refresh_token`), but the frontend never sends/stores the refresh token (R1-7). The report should distinguish API capability from the deployed client behavior.

---

## 10. Test Results (Exact)

All commands run from `E:\project\Patient360` using `.venv` (Python 3.11.9).

| Check | Command | Result |
| :--- | :--- | :--- |
| Targeted review suite | `python -m pytest tests/unit/test_rate_limit.py tests/integration/test_phase9a_hardening.py tests/unit/test_security.py tests/integration/test_neon_postgres_compatibility.py -v` | **29 passed, 1 warning in 4.90s** (rate limit 7, hardening 13, security 6, neon 3) |
| Full offline suite | `python -m pytest` | **260 passed, 3 skipped, 2 warnings in 24.51s** |
| Ruff | `python -m ruff check backend tests evaluation scripts` | **All checks passed!** |
| MyPy | `python -m mypy backend` | **Success: no issues found in 100 source files** |
| Alembic head | `alembic heads` | **`9a1b2c3d4e5f (head)`** |
| Alembic upgrade/downgrade/upgrade | temp SQLite file | **Succeeded**; final `alembic check`: **No new upgrade operations detected.** |
| Revocation cleanup/idempotency | in-memory SQLite probe | `purged=1`, `check_before=False`, `revoke_1=True`, `check_after=True`, `revoke_2_duplicate=False` |
| DB-unavailable revocation | unreachable PostgreSQL session | `is_token_revoked` raised `OperationalError` (fail-closed); `revoke_token_payload` raised `OperationalError` (not persisted) |
| Shared-binary deletion | in-memory SQLite + temp files | `rows=2 same_path=True exists_before=True`; after one delete `exists_after_one_delete=False rows_still=2` |

The 3 skipped tests are the opt-in live infrastructure tests (`RUN_LIVE_INFRA_TESTS=1`), unchanged from the baseline. No test was weakened or suppressed. Live PostgreSQL/Qdrant/Ollama tests were not re-run as part of this review.

---

## 11. Recommendations (Priority Order)

1. **Fix R4-5 before Phase 9B/deployment.** Reference-count or namespace storage paths; add a regression test with two documents/patients sharing identical bytes.
2. Make vector/BM25 deletion durable and revalidate retrieved chunks against `Document.is_deleted=False` before RAG prompt assembly (R4-8, R4-10, R6-2).
3. Add DB uniqueness for upload dedup or serialize per hash (R4-6).
4. Configure `TRUSTED_PROXY_IPS` for Render/nginx and verify real client IPs in staging (R2-5).
5. Send the refresh token on logout and/or add refresh-token rotation + session binding; fix the `/metrics` token-type check (R1-6, R1-7, R1-9, R1-10).
6. Add a periodic stale-job sweeper, job timeout/heartbeat, and require write permission for ingestion/retry endpoints (R3-5, R3-6, R3-10, R3-12).
7. Enforce upload size before reading into memory and sanitize `Content-Disposition` (R4-11, R4-12).
8. Run `alembic upgrade head` against a disposable PostgreSQL database in staging (R5-6).

---

## 12. Final Verdict

### **BLOCKED**

Phase 9A's JWT, rate-limiting, job-recovery, and atomic-write changes are implemented soundly and all offline gates pass. However, the review confirmed a **CRITICAL cross-document binary deletion defect** (R4-5) in the document storage/deletion path: two documents (including documents belonging to different patients) can share one content-addressed PDF, and deleting either one unlinks the other's binary. This enables cross-tenant document loss and directly contradicts the “cleanup is safe” expectation. It must be fixed, with a regression test, before Phase 9B deployment.

Once R4-5 and the high-priority warnings (R4-8, R2-5, R1-7) are addressed, the remaining findings are compatible with **APPROVED WITH WARNINGS**.
