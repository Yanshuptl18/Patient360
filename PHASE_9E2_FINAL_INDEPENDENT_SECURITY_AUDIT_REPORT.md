# Patient360 — Phase 9E.2 Final Independent Security Audit Report

**Date:** 2026-12-16
**Project:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`
**Previous phase:** Phase 9E.1 — Targeted Security Remediation (COMPLETE)
**Report:** `PHASE_9E2_FINAL_INDEPENDENT_SECURITY_AUDIT_REPORT.md`
**Mode:** AUDIT ONLY — read-only inspection; no code, configuration, test, migration, or documentation changes; no commit, push, deploy, or external service modification.

---

## 1. Executive summary

This is the final independent security audit of Patient360 following Phase 9E.1 remediation. The objective was to determine whether the application is ready for production, with emphasis on patient data isolation, authentication/authorization, application security, and production infrastructure controls.

**Overall verdict: NOT READY FOR PRODUCTION.**

No Critical-severity findings remain, and the HIGH-severity cross-patient vector-search exposure (F-01) identified in Phase 9E has been **independently verified as fixed**. However, several Medium- and Low-severity production controls remain unverified or unimplemented, most notably:

- Qdrant local deployment runs without API authentication and lacks explicit network-exposure hardening (NEW-01, Medium).
- PostgreSQL TLS (`sslmode=require`) is not mandated at the connection/Compose level (NEW-02, Medium).
- Refresh-token rotation is not implemented; a stolen refresh token remains valid until natural expiry or logout (NEW-03, Medium).
- Access tokens are stored in `localStorage` with no rotation (NEW-04, Medium-Low).
- Free-tier durability and external-provider quotas (Render, Neon, Qdrant, Vercel, Gemini) are configured but not externally verified (section 9).
- Deployed-layer verification (Vercel response headers, Render readiness, live Qdrant/PostgreSQL parity) cannot be performed without accounts/credentials and is classified UNVERIFIED.

The application architecture is sound for a **synthetic-data, zero-cost demonstration staging deployment**, but it does not meet the bar for production readiness because critical deployment controls remain unverified and several Medium-severity hardening items are outstanding.

---

## 2. Audit methodology

- **Read-only inspection:** All source, configuration, migration, test, and documentation files were read only. No file was created, modified, deleted, or moved except the required audit report itself.
- **Independent verification:** Phase 9E.1 fixes were re-verified by reading the actual patched files and by executing an isolated in-memory Qdrant reproduction (temporary directory, no repository modification).
- **Test execution:** Existing test suite and the Phase 9E.1 regression suite were executed without modification.
- **No secrets exposed:** No secret values were read or printed. Secret-like patterns in test fixtures were noted only by file/line.
- **Synthetic data only:** All reproduction used synthetic in-memory fixtures; no real patient data and no external provider access.
- **Classification:** Findings are classified as Critical, High, Medium, Low, or Informational, each with verification status (Confirmed / Verified / Unverified / Documented Limitation).

---

## 3. Scope and files inspected

### Security-critical backend
- `backend/schemas/vector.py` — `VectorSearchRequest` schema (patient_id now required)
- `backend/api/v1/vector.py` — dense vector search route
- `backend/vector/store.py` — Qdrant vector store adapter (`search`, `upsert_chunks`, `ensure_collection`)
- `backend/core/security.py` — JWT creation/decoding, bcrypt passwords
- `backend/api/deps.py` — `get_current_user`, `require_role`, `require_roles`
- `backend/auth/service.py` — demo personas, authentication, seeding
- `backend/auth/revocation.py` — server-side JWT/session revocation (`jti`/`sid`)
- `backend/core/config.py` — settings and production validation guardrails
- `backend/documents/service.py` — document read/write authorization (fail-closed `user=None`)
- `backend/documents/storage.py` — content-addressed atomic storage adapter
- `backend/rag/service.py`, `backend/rag/prompt.py`, `backend/rag/citations.py`, `backend/rag/safety.py` — RAG pipeline
- `backend/retrieval/service.py` — hybrid retrieval + SQL revalidation
- `backend/agents/tools.py`, `backend/agents/graph.py`, `backend/agents/service.py` — agent tools, HITL gate, workflow persistence
- `backend/api/v1/auth.py` — login, demo-login, refresh, logout, user provisioning
- `backend/api/v1/rag.py` — RAG query endpoint
- `backend/api/v1/documents.py`, `backend/api/v1/research.py`, `backend/api/v1/patients.py`, `backend/api/v1/agents.py`
- `backend/core/rate_limit.py` — per-process sliding-window rate limiter
- `backend/jobs/service.py`, `backend/models/job.py` — ingestion job leases, heartbeat, recovery
- `backend/core/database.py` — engine, session, connectivity probe

### Frontend
- `frontend/src/services/api.ts` — API client (token from `localStorage`)
- `frontend/src/features/auth/AuthContext.tsx` — session restore, logout, auth-expiry event
- `frontend/src/features/auth/LoginModal.tsx`, `frontend/src/components/DemoRoleSelector.tsx`
- `frontend/src/features/documents/DocumentList.tsx`, `DocumentUploadModal.tsx`, `SemanticSearchModal.tsx`
- `frontend/vercel.json` — Vercel build/headers/rewrites

### Configuration & deployment
- `render.yaml` — Render Free blueprint (no disk, ephemeral, demo flag)
- `deployment/docker-compose.prod.yml` — production Compose (required secrets now)
- `deployment/nginx/nginx.conf`, `deployment/nginx/nginx.conf.template` — security headers (Docker topology)
- `.env.example`, `PRODUCTION_ENVIRONMENT_VARIABLES.md`, `DEPLOYMENT.md`, `ARCHITECTURE.md`

### Prior reports (historical evidence, not proof)
`PHASE_9A_*` through `PHASE_9E1_TARGETED_SECURITY_REMEDIATION_REPORT.md`.

---

## 4. Previous findings independently verified

| ID (Phase 9E) | Severity | Finding | Independent verification result | Status |
| :--- | :--- | :--- | :--- | :--- |
| F-01 | HIGH | `POST /api/v1/vector/search` unfiltered when `patient_id` omitted; leaked all patients' chunks | Reproduced with isolated in-memory Qdrant: filtered returns `patient-A` only; `None`/`""`/`"   "` all rejected with `ValueError("patient_id is required for vector search")` | **VERIFIED FIXED** |
| F-02 | MEDIUM | Vercel frontend had no security headers (headers existed only in nginx) | `frontend/vercel.json` now defines CSP, `X-Frame-Options: DENY`, `nosniff`, Referrer-Policy, Permissions-Policy, HSTS. Deployed response headers **UNVERIFIED** (no deployment authorized) | FIXED (config) / deployed unverified |
| F-03 | MEDIUM | Only 5 of 10 seeded demo documents restorable after ephemeral restart | 5 additional curated synthetic PDFs added; seeder title set equals `DEMO_DOCUMENTS` exactly (asserted by test) | **VERIFIED FIXED** |
| F-04 | MEDIUM | Production Compose shipped weak default credentials (Postgres password, Qdrant key) | `docker compose config` valid with required values; exits 1 with clear "must be set" errors when missing. Weak literal strings removed | **VERIFIED FIXED** |
| (Low) | Low | `user=None` document read not fail-closed | `ensure_document_read_access` raises `AuthorizationError` when `user is None` for patient-linked documents | **VERIFIED FIXED** |

No previously reported finding regressed. Full backend suite: **344 tests, 340 passed, 4 skipped (live-gated), 0 failures**; 15 Phase 9E.1 regression tests pass.

---

## 5. New security findings

### NEW-01 — Medium — Qdrant local deployment lacks API authentication / network exposure hardening

- **Affected component:** `deployment/docker-compose.prod.yml` (qdrant service), `backend/vector/store.py` (Qdrant client connection)
- **Evidence:** The Qdrant container runs `qdrant/qdrant:latest` with no `QDRANT__SERVICE__API_KEY` or equivalent authentication configured. It listens on the internal Compose network only (ports not published to host), but if the network is shared with untrusted workloads or the container is exposed, vectors (including patient chunk content and metadata) could be read without authentication.
- **Reproduction (safe, config inspection):** No API key env var is set on the qdrant service in `docker-compose.prod.yml`; the backend connects with `api_key=settings.QDRANT_API_KEY or None` (`store.py:76`).
- **Impact:** Unauthorized read of vector payloads containing patient IDs, document content, and titles; potential vector-store denial of service.
- **Recommended remediation:** Enable Qdrant API key authentication (`QDRANT__SERVICE__API_KEY`) and set `QDRANT_API_KEY` in the backend env; restrict the Compose network or publish no ports; verify the backend fails closed when the key is missing in production.
- **Verification status:** Confirmed (configuration inspection only; no cluster accessed).

### NEW-02 — Medium — PostgreSQL TLS (`sslmode=require`) not mandated at connection level

- **Affected component:** `backend/core/config.py`, `deployment/docker-compose.prod.yml`, `PRODUCTION_ENVIRONMENT_VARIABLES.md`
- **Evidence:** The production validator requires `DATABASE_URL` to start with `postgres://`/`postgresql://`/`postgresql+` (`config.py:142-143`) but does not require `sslmode=require`. `PRODUCTION_ENVIRONMENT_VARIABLES.md:19` documents the Neon pooled URL with `sslmode=require`, but the code does not enforce it. Neon Free requires TLS.
- **Impact:** Without `sslmode=require`, a misconfigured connection could fall back to plaintext, exposing credentials and patient data in transit.
- **Recommended remediation:** Add a production validation rule requiring `sslmode=require` (or `?sslmode=require`) in `DATABASE_URL` when `ENVIRONMENT=production`; document it in `PRODUCTION_ENVIRONMENT_VARIABLES.md`.
- **Verification status:** Confirmed (code inspection).

### NEW-03 — Medium — Refresh-token rotation not implemented

- **Affected component:** `backend/api/v1/auth.py` (`/refresh`), `backend/core/security.py` (`create_refresh_token`)
- **Evidence:** `/refresh` returns the same `refresh_token` unchanged (`auth.py:363`) and mints a new access token bound to the same `sid`. A compromised refresh token remains usable until its natural expiry (7 days) or until logout revokes the `sid`. No rotation, no reuse detection.
- **Impact:** Stolen refresh tokens allow continued access-token minting for the full refresh lifetime.
- **Recommended remediation:** Implement refresh-token rotation (issue a new refresh token, revoke the used one, detect reuse to invalidate the family).
- **Verification status:** Confirmed (code inspection).

### NEW-04 — Medium-Low — Access token in `localStorage` with no rotation / cookie protections

- **Affected component:** `frontend/src/services/api.ts` (`buildHeaders`), `frontend/src/features/auth/AuthContext.tsx`
- **Evidence:** Access token is read from and written to `localStorage` (`api.ts:66-68`, `AuthContext.tsx:24,107,126`). No `HttpOnly`/`SameSite` cookie mitigation exists because the token is not cookie-based. XSS can exfiltrate the token.
- **Impact:** Token theft via XSS leads to impersonation until expiry/revocation.
- **Recommended remediation:** Evaluate `HttpOnly` cookie storage or short access-token lifetimes; maintain CSP (now present) to reduce XSS surface.
- **Verification status:** Confirmed (code inspection).

### NEW-05 — Low — `hospital_admin` is admin-equivalent on several platform routes

- **Affected component:** `backend/api/deps.py` (`ADMIN_ROLES`, `require_role`/`require_roles`), `backend/api/v1/auth.py`
- **Evidence:** `ADMIN_ROLES = {"admin", "hospital_admin"}` (`deps.py:63`). `require_role("admin")` and `require_roles(["admin"])` admit `hospital_admin`. A hospital administrator can list all users (`/auth/users`) and provision non-admin users. Patient deletion is disabled under `DEMO_ACCOUNTS_ENABLED`.
- **Impact:** Broader authority than the "Hospital Administrator" label implies; not an escalation to the `admin` role itself (creation of admin/hospital-admin accounts is blocked at `auth.py:451-457`).
- **Recommended remediation:** Define an explicit per-route permission matrix; require `admin` strictly for system-destructive operations.
- **Verification status:** Confirmed (documented design limitation from Phase 9B/9C).

### NEW-06 — Low — No CSRF / cookie-based session (architectural note)

- **Affected component:** Frontend authentication (`AuthContext.tsx`, `api.ts`)
- **Evidence:** Authentication uses bearer JWT in `localStorage`, transmitted on every request. Traditional cookie-based CSRF does not apply because there are no cookies; however, the absence of cookie storage means CSRF via forged cross-origin requests is mitigated by CORS (explicit HTTPS origins only), while XSS remains the primary token-theft vector (see NEW-04).
- **Impact:** Informational/Low; no change required unless cookie auth is introduced.
- **Recommended remediation:** If cookie auth is ever adopted, add `SameSite=Strict/None` and CSRF double-submit tokens.
- **Verification status:** Documented architectural note.

### NEW-07 — Informational — `/health/release` exposes deployment metadata

- **Affected component:** `backend/api/v1/health.py` (`get_release_info`)
- **Evidence:** Endpoint returns `version`, `environment`, `git_commit_sha`, `database_backend`, `storage_mode`, `llm_provider`, `llm_model`, `ocr_tesseract_available`. No secrets. Authenticated in production? The route has no explicit dependency (`router.get("/release")` is mounted under `api_router` without `get_current_user` in `health.py`, but all v1 routes may be subject to global auth middleware — not present here).
- **Impact:** Minor reconnaissance aid (version, storage mode, LLM provider). No secret disclosure.
- **Recommended remediation:** Consider restricting to authenticated/administrative callers or removing `git_commit_sha` from unauthenticated responses.
- **Verification status:** Confirmed (code inspection).

### NEW-08 — Informational — Deterministic evaluation benchmark accessible to any authenticated user

- **Affected component:** `backend/evaluation/runner.py`, `backend/api/v1/evaluation.py`
- **Evidence:** The 50-item benchmark is a deterministic simulation over frozen `mock_context` (never queries real retrieval/PostgreSQL). Any authenticated user can trigger runs and read all results (`run_benchmark` requires only `get_current_user`).
- **Impact:** Consumes CPU; benchmark results visible to non-admins. No patient data exposed.
- **Recommended remediation:** Label clearly as simulated harness; restrict to admin/hospital_admin if results should be operator-facing.
- **Verification status:** Confirmed (code inspection).

### NEW-09 — Informational — Demo identities are public when `DEMO_ACCOUNTS_ENABLED=true`

- **Affected component:** `backend/auth/service.py` (`DEMO_PERSONAS`, `ensure_demo_user_and_permissions`), `render.yaml`
- **Evidence:** `render.yaml` sets `ENVIRONMENT=production` and `DEMO_ACCOUNTS_ENABLED=true`. `demo_accounts_enabled()` returns `True` based on `DEMO_ACCOUNTS_ENABLED` even in production. `seed_default_users` is blocked in production, but `ensure_demo_user_and_permissions` provisions demo users on demand. Anyone can select `system_admin`.
- **Impact:** By design for synthetic-data public demo; not an escalation bug, but must not be used with real patient data.
- **Recommended remediation:** Keep `DEMO_ACCOUNTS_ENABLED=false` for any non-demo deployment; document the public-admin persona risk.
- **Verification status:** Confirmed (documented design).

---

## 6. Severity classification summary

| Severity | Count | Findings |
| :--- | :--- | :--- |
| Critical | 0 | — |
| High | 0 | F-01 was High but is now Verified Fixed |
| Medium | 4 | NEW-01 (Qdrant auth), NEW-02 (PostgreSQL TLS), NEW-03 (refresh rotation), NEW-04 (localStorage token) |
| Low | 3 | NEW-05 (hospital_admin scope), NEW-06 (CSRF note), plus documented limitations |
| Informational | 4 | NEW-07 (release metadata), NEW-08 (eval benchmark), NEW-09 (public demo identities), plus prior documented notes |

---

## 7. Reproduction evidence for confirmed vulnerabilities

### F-01 (now fixed) — isolated in-memory Qdrant reproduction

Before fix (Phase 9E):
```text
filtered   -> ['patient-A']
unfiltered -> ['patient-A', 'patient-B']   # EXPOSED
```

After fix (Phase 9E.1, independently re-verified):
```text
filtered   -> ['patient-A']
None       -> ValueError("patient_id is required for vector search")
""         -> ValueError("patient_id is required for vector search")
"   "      -> ValueError("patient_id is required for vector search")
```

No Qdrant search executes after failed authorization (route returns 403 before `get_vector_store()`).

---

## 8. Test execution results

| Check | Command | Exit | Result |
| :--- | :--- | :--- | :--- |
| Ruff | `.\.venv\Scripts\python.exe -m ruff check .` | 0 | All checks passed |
| MyPy | `.\.venv\Scripts\python.exe -m mypy backend` | 0 | No issues in 102 source files |
| Full backend suite | `.\.venv\Scripts\python.exe -m pytest tests -q` | 0 | **344 tests, 340 passed, 4 skipped, 0 failed** |
| Phase 9E.1 regressions | `pytest tests/integration/test_phase9e1_remediation.py -q` | 0 | **15 tests, 15 passed, 0 skipped** |
| Frontend type-check | `npm run type-check` | 0 | 0 errors |
| Frontend tests (Vitest) | `npm test` | 0 | 8 files, 24 tests passed |
| Frontend build | `npm run build` | 0 | Success (JS 402.12 kB / gzip 92.44 kB; CSS 37.69 kB / gzip 6.95 kB) |
| Alembic heads | `.\.venv\Scripts\python.exe -m alembic heads` | 0 | `3f7a9c1d2e40 (head)`, single head |
| Alembic history | `.\.venv\Scripts\python.exe -m alembic history` | 0 | 5 linear revisions |
| Compose config (with secrets) | `docker compose -f deployment/docker-compose.prod.yml config` | 0 | Valid |
| Compose config (missing secrets) | same, variables unset | 1 | Clear "must be set" errors |
| npm audit --omit=dev | `npm audit --omit=dev` | 0 | 0 production vulnerabilities |
| npm audit (all) | `npm audit` | 1 | 8 dev-toolchain vulnerabilities (4 moderate, 1 high, 3 critical) |

The 4 skipped tests are pre-existing live-gated tests (`RUN_LIVE_INFRA_TESTS=1`): `test_phase2_live_infra.py:71`, `:129`, `test_phase3_live_services.py:45`, `test_phase9a2_storage_integrity.py:581`. Reported as skipped, never counted as passed.

### Missing test coverage (observed, not added per read-only rule)
- No test asserts `VectorSearchRequest` rejects missing/null `patient_id` at the FastAPI layer (covered indirectly by Phase 9E.1 tests, which exist).
- No test verifies production `sslmode=require` enforcement (NEW-02 not covered).
- No test covers Qdrant API-key authentication (NEW-01 not covered).
- No test covers refresh-token rotation (NEW-03 not implemented).

---

## 9. Production deployment verification status

| Control | Status | Notes |
| :--- | :--- | :--- |
| Vector search patient isolation | Verified | Fixed and re-verified with isolated reproduction |
| Document read fail-closed (`user=None`) | Verified | Code inspection + logic confirmed |
| Secrets not defaulted (Compose) | Verified | `docker compose config` fails clearly without values |
| Production startup guardrails (`config.py`) | Verified (code) | Mock LLM, demo mode, debug, localhost CORS rejected in production; not executed against live DB |
| Qdrant API auth / network hardening | Unverified | NEW-01; no cluster accessed |
| PostgreSQL `sslmode=require` enforcement | Unverified | NEW-02; code does not enforce it |
| Refresh-token rotation | Unimplemented | NEW-03; not implemented |
| Deployed Vercel security headers | UNVERIFIED | Config present; no deployment authorized |
| Deployed Render readiness | UNVERIFIED | No Render account accessed |
| Live Qdrant / PostgreSQL parity | UNVERIFIED | `alembic check` against local Postgres failed (DB not running); isolated SQLite parity passed |
| Free-tier quotas (Render/Neon/Qdrant/Vercel/Gemini) | Documented, not verified | Checked against official docs on 2026-12-16; exact Gemini quotas not guaranteed/published |

**Conclusion on deployment verification:** Critical deployment controls (Qdrant auth, PostgreSQL TLS, refresh rotation) are either unimplemented or unverified against live infrastructure. Production readiness cannot be claimed.

---

## 10. Remaining remediation recommendations

**Before production (blocking):**
1. Implement Qdrant API-key authentication and restrict network exposure (NEW-01).
2. Enforce `sslmode=require` in `DATABASE_URL` for production (NEW-02).
3. Implement refresh-token rotation with reuse detection (NEW-03).
4. Complete external setup and verification: Neon project, Qdrant cluster/collection/indexes, Render env vars, one-time seeding, Vercel project; verify `/health/ready`, five demo logins, curated PDF SHA-256 download, one grounded RAG query.
5. Verify deployed Vercel response headers and Render readiness post-deployment.

**Before or shortly after production (non-blocking):**
6. Evaluate `HttpOnly` cookie storage or shorter access-token lifetimes to mitigate `localStorage` theft (NEW-04).
7. Define explicit per-route permission matrix for `hospital_admin` vs `admin` (NEW-05).
8. Restrict `/health/release` and evaluation benchmark to authenticated/administrative callers (NEW-07, NEW-08).
9. Address dev-only npm vulnerabilities in a separate dependency-upgrade change.
10. Document automated-backup absence; keep manual `pg_dump` and Git-backed PDFs as the ₹0 recovery strategy.

---

## 11. Final production-readiness verdict

**NOT READY FOR PRODUCTION.**

Rationale: Although the HIGH-severity cross-patient vector-search exposure is fixed and independently verified, and the application is well-architected for a **synthetic-data, zero-cost demonstration staging deployment**, Critical deployment controls remain unimplemented or unverified:

- Qdrant authentication/network hardening (NEW-01, Medium, unimplemented).
- PostgreSQL TLS enforcement (NEW-02, Medium, unimplemented in code).
- Refresh-token rotation (NEW-03, Medium, unimplemented).
- Deployed-layer verification (Vercel headers, Render readiness, live Qdrant/PostgreSQL parity) is impossible without accounts/credentials and is classified UNVERIFIED.

The instruction states: *"Do not claim production readiness if critical deployment controls remain unverified."* Accordingly, the project is **NOT READY FOR PRODUCTION**. It may be suitable for a controlled, synthetic-data staging/demo deployment after the blocking remediation items above are completed and externally verified.

---

## 12. Git safety confirmation (final)

- Branch: `main` (unchanged)
- HEAD: `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged, matches expected)
- Staged: none
- Commits: none; Pushes: none; Deploys: none; Resets: none
- Prior modifications and all reports preserved (48 modified tracked files, 36 untracked entries including this report)
- Only new file in this phase: `PHASE_9E2_FINAL_INDEPENDENT_SECURITY_AUDIT_REPORT.md`
- No application source, test, configuration, migration, or documentation was modified.
