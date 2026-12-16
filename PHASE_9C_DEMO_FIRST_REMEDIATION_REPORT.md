# Patient360 Phase 9C — Demo-First Security and Production Blocker Remediation Report

**Date:** 2026-12-16
**Project:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged)
**Mode:** Local remediation. No commit, push, deploy, staging, migration against a real database, paid API call, or real patient data.

---

## 1. Executive summary

Phase 9C remediated the confirmed Phase 9B findings and converted the product to a demo-first authentication model. All work is local and verified with the existing plus new regression tests: **321 tests collected, 317 passed, 4 skipped** (the four opt-in live-infrastructure tests), Ruff clean, MyPy clean (100 files), frontend type-check/Vitest/build clean, and the full Alembic chain verified on an isolated synthetic SQLite database (`upgrade head → alembic check → downgrade -1 → upgrade head`).

Confirmed Phase 9B findings and their final state:

| # | Finding | Status |
| :--- | :--- | :--- |
| 1 | H-1: research API lacked patient authorization | **FIXED AND TESTED** |
| 2 | `hospital_admin` could create `admin` users | **FIXED AND TESTED** |
| 3 | Unlinked documents had no ownership scope | **FIXED AND TESTED** |
| 4 | H-2: Render used ephemeral `/tmp` document storage | **FIXED BUT NOT FULLY VERIFIED** (configuration corrected; no Render disk was provisioned) |
| 5 | H-3: OTP unusable in production | **NOT APPLICABLE TO DEMO PRODUCT** — OTP removed from the intended demo flow |
| 6 | `require_role` called with a list denied `hospital_admin` audit logs | **FIXED AND TESTED** |
| 7 | Missing CSP/HSTS | **FIXED AND TESTED** (backend headers); nginx configuration **REQUIRES EXTERNAL VERIFICATION** in the deployed proxy |
| 8 | No backup/recovery plan | Documented here; automation **REQUIRES EXTERNAL CONFIGURATION** |
| 9 | Dev-only npm vulnerabilities | Reviewed; production dependencies remain clean; upgrade **REQUIRES EXTERNAL/OPTIONAL** action |

**Product decision that changed the brief:** the repository actually contained **five** demo personas, not four. The product owner explicitly decided to keep all five (Doctor, Nurse, Hospital Administrator, Patient, System Administrator), clearly labeled as demo accounts. The implementation and tests therefore use five. Every persona still authenticates without OTP, and the backend still maps a fixed key to a fixed identity.

**Verdict: CONDITIONALLY READY** (see section 17 for reasoning).

---

## 2. Original Git baseline

| Item | Value |
| :--- | :--- |
| Branch | `main` |
| HEAD | `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` |
| Staged files | 0 |
| Modified tracked files at start | 27 (all Phase 9A/9A.1/9A.2/9A.3 work) |
| Untracked code/test/migration files at start | 9 |
| Untracked reports at start | 16 (incl. the Phase 9B audit report) |
| Commits/pushes/deployments | None |

All pre-existing modified and untracked files were preserved. No destructive Git operation was used.

---

## 3. Exact changes made

### Backend

| File | Change |
| :--- | :--- |
| `backend/patients/service.py` | Added `get_authorized_patient_ids(db, user)` (returns `None` for platform-wide admins, otherwise the user's permissioned patient ids) used by research listing. |
| `backend/documents/service.py` | Added the explicit document authorization scope model (`is_privileged_document_user`, `is_shared_library_document`, `ensure_document_read_access`, `ensure_document_write_access`); `get_document` and `delete_document` now enforce it; non-admin uploads without a patient are rejected. |
| `backend/api/v1/documents.py` | Upload now rejects a missing `patient_id` with 400 `PATIENT_REQUIRED`. |
| `backend/ingestion/service.py`, `backend/jobs/service.py` | Write checks now delegate to the shared document write-scope helper (covers unlinked documents). |
| `backend/research/service.py` | Every method now takes the requesting `User`; listing joins `Document` and filters to authorized patients plus the shared literature library; get/compare/export validate access to every id; extraction resolves the document through `get_document`. |
| `backend/api/v1/research.py` | Passes `current_user` into every research service call. |
| `backend/auth/service.py` | Added `demo_accounts_enabled()`; demo provisioning honors `DEMO_ACCOUNTS_ENABLED` independently of `DEMO_MODE`. |
| `backend/api/v1/auth.py` | Demo login rate-limited and gated by `demo_accounts_enabled()`; demo persona emails cannot password-login; `hospital_admin` cannot provision `admin`/`hospital_admin`; audit logs use `require_roles`; OTP marked as legacy. |
| `backend/core/config.py` | New `DEMO_ACCOUNTS_ENABLED` setting (default `False`). |
| `backend/main.py` | Added a security-header middleware (CSP, HSTS in production, nosniff, frame denial, referrer and permissions policy). |
| `backend/api/v1/health.py` | Ephemeral storage in production is now reported **DOWN**, never as production-ready. |
| `backend/api/v1/patients.py` | Irreversible patient purge is disabled when `DEMO_ACCOUNTS_ENABLED` is on. |

### Configuration / deployment

| File | Change |
| :--- | :--- |
| `render.yaml` | `STORAGE_MODE=persistent`, `STORAGE_LOCAL_PATH=/var/data/patient360_documents`, a `/var/data` disk declaration, `DEMO_ACCOUNTS_ENABLED=true`, and documentation of the disk/plan and public-demo caveats. |
| `deployment/nginx/nginx.conf`, `nginx.conf.template` | Added CSP and HSTS; removed the obsolete `X-XSS-Protection`; kept frame/nosniff/referrer/permissions headers. |
| `.env.example` | Documented `DEMO_ACCOUNTS_ENABLED`. |

### Frontend

| File | Change |
| :--- | :--- |
| `frontend/src/features/auth/LoginModal.tsx` | Rewritten as a demo-only access portal: no OTP tab, no registration, no email form. Five demo accounts with a synthetic-data notice. |
| `frontend/src/components/DemoRoleSelector.tsx` | Added an explicit "Demo accounts · synthetic data only" label. |
| `frontend/src/__tests__/otp_unavailable.test.tsx` | Rewritten (same file) to assert the demo-only UI: no OTP/registration surfaces and exactly five demo accounts. |

### Tests

| File | Change |
| :--- | :--- |
| `tests/integration/test_phase9c_remediation.py` | **New** — 18 regression tests (below). |
| `tests/integration/test_auth.py` | Audit-trail test now uses `reviewer@patient360.org` because persona emails are barred from password login. |
| `tests/integration/test_phase9a3_remediation.py`, `tests/integration/test_phase9a_hardening.py` | Two job tests now use the admin actor, because their fixture documents are unlinked and therefore administratively scoped. Assertions were not weakened. |

### Not changed
- No migration was added (the fixes required no schema change).
- No existing migration was modified.
- JWT validation, session revocation, patient isolation and RAG authorization were not relaxed.
- RAG, citations, agents and HITL behavior are untouched.

---

## 4. Demo login architecture (five accounts)

**Flow:** the browser shows five fixed cards → clicking one sends `POST /api/v1/auth/demo-login` with only `{"role_key": "<fixed key>"}` → the backend looks the key up in `DEMO_PERSONAS` → it provisions/repairs the fixed persona user and its patient permissions → it issues a normal access + refresh JWT pair (same `sid`, `jti`, expiry and revocation as any login).

**Fixed identities (`backend/auth/service.py:62-108`):**

| Key | Email | Role | Intended workspace |
| :--- | :--- | :--- | :--- |
| `doctor` | doctor@patient360.org | doctor | Clinical dossiers, RAG, timeline, agents, research |
| `nurse` | nurse@patient360.org | nurse | Care coordination, timeline, documents |
| `hospital_admin` | hospital_admin@patient360.org | hospital_admin | Operational dashboard, audit logs |
| `patient` | patient@patient360.org | patient | Personal portal, isolated to SYNTH-10001 |
| `system_admin` | admin@patient360.org | admin | Administration, evaluation lab, audit logs |

**Enforced controls (each verifiable in the code):**
- Only the five keys are accepted; anything else returns 400 `INVALID_DEMO_ROLE` (`backend/auth/service.py:154-159`; tested).
- The client cannot supply a user id, email or role: the request schema only has `role_key` and extra fields are ignored (tested with `role=admin` and a forged email).
- Normal JWT issuance: HS256 signature, 30-minute access token, 7-day refresh token, `jti`, `sid`, `exp`, `iat` (`backend/core/security.py:27-72`).
- Session revocation is preserved: logout revokes `jti` and `sid`, and the token is rejected afterwards (tested end-to-end).
- `get_current_user` still validates signature, type, revocation and active user on every request.
- Role authorization and patient isolation are unchanged and still enforced by the routes.
- Demo login is rate-limited with the login limits (`backend/api/v1/auth.py`, scope `auth:demo-login`; tested for a 429).
- Demo events are audit-logged with email/role only, never credentials.
- Password login for persona emails is rejected, so the known demo credential cannot authenticate a persona directly (tested).
- `DEMO_ACCOUNTS_ENABLED` is the explicit deployment opt-in; `DEMO_MODE` remains a development convenience and is still forbidden in production configuration (`backend/core/config.py:113-191`).

**Public-demo consequences (documented, intentional):** anyone may become any of the five identities, including the administrative ones. The deployment must contain synthetic data only, and irreversible patient deletion is disabled while `DEMO_ACCOUNTS_ENABLED` is on (`backend/api/v1/patients.py`).

---

## 5. OTP removal and its scope

- The login UI no longer exposes OTP, registration or email verification; `LoginModal` is demo-only and the frontend regression test asserts the absence of those surfaces.
- Public self-registration is no longer reachable from the product UI. The backend OTP endpoints remain as legacy code, are disabled in production (`_ensure_otp_available`), are documented as such in `backend/api/v1/auth.py`, and are not part of the demo flow.
- No email provider (Resend, SMTP, SendGrid) was added.
- `AuthContext`/`api.ts` still expose `requestOtp`/`verifyOtp` as unused legacy methods; they are not called by any UI component.
- **H-3 status: NOT APPLICABLE TO DEMO PRODUCT — OTP REMOVED FROM INTENDED DEMO AUTHENTICATION FLOW.** No email OTP system was implemented. The Phase 9B report carries an appended status note (its original content is preserved).

---

## 6. Research authorization fixes (H-1) — FIXED AND TESTED

- **Listing:** `ResearchService.list_studies` joins `Document`, excludes soft-deleted documents, and for non-admins restricts to `Document.patient_id IN (authorized ids)` or the shared non-patient research literature (`doc_type = research_paper`).
- **Retrieval:** `get_study` uses the same authorized query, so an unauthorized id returns 404 exactly like a missing one (no existence oracle).
- **Comparison:** `compare_studies` deduplicates the requested ids and rejects the entire request with 404 unless every id is found and authorized (prevents mixing dossiers into one matrix).
- **Export:** goes through `compare_studies`, so it inherits the same validation.
- **Extraction:** `extract_study_from_document` resolves the document with `get_document`, which enforces patient read access (or the literature/system scope), before reading chunks.
- **Server-side only:** the router passes the authenticated user; no patient id comes from the request.

Tests (`tests/integration/test_phase9c_remediation.py`): authorized-only listing; direct retrieval blocked (404); mixed comparison blocked (404); export blocked (404); extraction blocked (403) with no study row created; authorized extraction and comparison still succeed; shared literature stays visible.

---

## 7. Privilege escalation fixes (MEDIUM) — FIXED AND TESTED

`backend/api/v1/auth.py` `admin_create_user` now rejects `admin` and `hospital_admin` role provisioning unless the caller's own role is exactly `admin`. `hospital_admin` may still create ordinary clinical accounts. Public registration (OTP) was already limited to reviewer/researcher/patient. Tests cover hospital-admin attempts for both privileged roles (403), hospital-admin ordinary provisioning (201), and a system admin creating an admin (201).

---

## 8. Document ownership fixes (MEDIUM) — FIXED AND TESTED

Explicit scope model in `backend/documents/service.py`:

1. **Patient-scoped** (`patient_id` set): patient read/write permission, as before.
2. **Shared research library** (no patient, `doc_type = research_paper`): any authenticated user may read the literature; only administrators may mutate it.
3. **System-owned** (no patient, any other type): administrators only.

Additional rules: the upload API rejects documents without a patient (400 `PATIENT_REQUIRED`); ingestion/recovery/enqueue/retry use the same write-scope helper; a document is never globally readable merely because `patient_id` is NULL. Tests cover 403 for read/download/delete/ingest of a system document by a regular user, 200 for an admin, read-only library access, admin-only library deletion, and the upload rejection.

---

## 9. Persistent storage configuration (H-2) — FIXED BUT NOT FULLY VERIFIED

- `render.yaml` now declares a `/var/data` disk and sets `STORAGE_MODE=persistent` with `STORAGE_LOCAL_PATH=/var/data/patient360_documents`.
- `check_storage_health` returns **DOWN** for ephemeral storage in production and for a persistent path outside `/var/data` or an unmounted disk; it never labels ephemeral storage as production-ready (tested via `check_storage_health` with production settings).
- Production config validation already required `/var/data/...` for persistent mode (`backend/core/config.py:163-172`).
- Local development is unchanged (`./storage/documents` when not production).
- Atomic writes and reference-aware deletion were untouched and their tests still pass.

**Verification boundary:** this is *configuration verification*, not *Render persistence verification*. No Render disk was provisioned and the blueprint's disk requires a Render instance type that supports disks (the file still declares `plan: free`, which cannot attach one). Actual durability across deploys is **REQUIRES EXTERNAL CONFIGURATION**.

---

## 10. Audit log authorization fix (MEDIUM) — FIXED AND TESTED

`/auth/audit-logs` now uses `require_roles(["admin", "hospital_admin"])` instead of passing a list to `require_role`. Tests assert admin 200, hospital_admin 200, reviewer 403 and unauthenticated 401. Least privilege is preserved: no ordinary role was granted access. In the current RBAC model `hospital_admin` is platform-wide for patient access, so its audit scope is the platform audit trail; a future multi-hospital deployment would need a tenant column to narrow it.

---

## 11. Security header implementation

- **Backend** (`backend/main.py`): every API response gets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, a locked-down CSP (`default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`) for non-documentation paths, and `Strict-Transport-Security` in production. Swagger/Redoc paths are exempt from CSP because they load CDN assets.
- **SPA (nginx):** CSP `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'`, plus HSTS, frame denial, nosniff, referrer and permissions policies. `'unsafe-inline'` is limited to styles because the React app uses inline style attributes; scripts have no `unsafe-eval`/`unsafe-inline`. If `VITE_API_URL` points at another origin, that origin must be added to `connect-src`.
- Tested on the backend (`test_security_headers_are_present`). The nginx configuration was not executed in this phase: **REQUIRES EXTERNAL VERIFICATION** in the proxy.

---

## 12. Backup and recovery plan

**Data inventory and relationships**
- PostgreSQL: the source of truth for patients, permissions, documents metadata (`file_path`, `file_hash_sha256`), chunks, timeline events, research studies, jobs, users, audit logs and Alembic history.
- PDF binaries: content-addressed files `{hash[:2]}/{hash}.pdf` referenced by `documents.file_path`. A binary may be shared by several document rows (identical content, possibly different patients).
- Qdrant: derived embeddings keyed by chunk id with `patient_id`/`document_id` payloads.
- Configuration: `.env`/platform secrets (never committed) and the Alembic revision chain in Git.

**Backup schedule (recommended)**
- PostgreSQL: Neon continuous PITR (plan dependent) plus a daily logical dump (`pg_dump --format=custom`) to encrypted offsite storage; 30-day retention, 12 monthly archives.
- PDF storage: daily snapshot/rsync of the Render disk (or volume) to encrypted object storage; same retention.
- Qdrant: weekly snapshot plus a snapshot before each deployment; or accept rebuild-from-PostgreSQL.
- Configuration/migrations: Git (already) plus a secrets manager export procedure (values never in the repository).
- Record integrity manifests: `documents.id, file_path, file_hash_sha256, patient_id` exported with each dump.

**Recovery procedures**
1. Restore PostgreSQL to a point in time (or load the dump), then `alembic current` must equal the deployed head.
2. Restore the PDF directory to the same `STORAGE_LOCAL_PATH`. Reconcile: every active document's `file_path` must exist, and every file's SHA-256 must match `file_hash_sha256` (shared binaries are expected to satisfy several rows).
3. Rebuild Qdrant if no snapshot is usable: recreate the collection (384-dim, Cosine) and re-embed every `document_chunks` row with the same embedding model, preserving chunk ids and patient/document payloads.
4. Restart the backend and verify `/health/ready` (database, vector store, storage, LLM, queue), `alembic current`, a sample PDF download hash, and a grounded RAG query with citations.
5. Re-run the reference-aware reclamation only after the database and files agree.

**Failure modes to remember:** losing PostgreSQL orphans the PDFs and Qdrant points; losing the PDFs leaves metadata that returns `FILE_MISSING`; losing Qdrant is fully recoverable from PostgreSQL (it is derived data), while PostgreSQL and the PDFs are not.

**Restore verification:** quarterly restore drill into an isolated environment with the checks in step 4. Automation is **REQUIRES EXTERNAL CONFIGURATION** (Neon backup settings, object storage, Qdrant snapshot credentials).

---

## 13. Frontend changes

- `LoginModal` is demo-only and clearly labels the five accounts as demo accounts with a synthetic-data notice.
- No OTP, registration, or email-verification links/UI remain in the demo flow.
- `DemoRoleSelector` keeps its loading (`Signing in...`), error, and active-role states; the AuthContext still handles 502/504 wake-up retries.
- Logout and session-expiry behavior are unchanged: only the access token is stored, a 401 dispatches `patient360:auth-expired`, and logout fires server revocation before clearing local state.
- No unsafe HTML rendering was introduced.
- **Dependency review (`npm audit`):** production dependencies remain at **0 vulnerabilities** (`--omit=dev`). The full tree reports 8 (3 critical, 1 high, 4 moderate) all in the dev toolchain (`cross-spawn`, `tinypool`, `esbuild`/`vite`/`vite-node`/`vitest`, `postcss-selector-parser`, `semver`). No upgrade was forced; `npm audit fix` (non-breaking) is the recommended next step, and the Vite 8 upgrade is a separate planned change. Status: **REQUIRES EXTERNAL/OPTIONAL ACTION** (no production exposure).

---

## 14. Test results

All backend commands from `E:\project\Patient360` with `.\.venv\Scripts\python.exe`; frontend from `frontend`.

| Check | Command | Exit | Result |
| :--- | :--- | :--- | :--- |
| Ruff | `python -m ruff check . --no-cache` | 0 | All checks passed |
| MyPy | `python -m mypy backend` | 0 | Success: no issues found in 100 source files |
| Backend suite | `python -m pytest tests -q` | 0 | **321 collected, 317 passed, 4 skipped** |
| New Phase 9C tests | `pytest tests/integration/test_phase9c_remediation.py` | 0 | **18 passed** |
| Live-gated tests | `pytest test_phase2_live_infra.py test_phase3_live_services.py test_phase9a2_storage_integrity.py -q -rs` | 0 | 4 SKIPPED (require `RUN_LIVE_INFRA_TESTS=1`); not reported as passed |
| Alembic heads | `python -m alembic heads` | 0 | `3f7a9c1d2e40 (head)` |
| Alembic history | `python -m alembic history` | 0 | 5 revisions, linear |
| Isolated migration cycle | `alembic upgrade head` / `alembic check` / `alembic downgrade -1` / `alembic upgrade head` with a temp SQLite URL | 0/0/0/0 | All passed; `No new upgrade operations detected` |
| Frontend type-check | `npm run type-check` | 0 | 0 errors |
| Frontend tests | `npm test` | 0 | 8 files, 24 tests passed |
| Frontend build | `npm run build` | 0 | Success (JS 401.29 kB, gzip 92.19 kB; CSS 37.69 kB) |

**The 4 skips** are the pre-existing opt-in live tests (`test_live_postgres_connectivity_and_crud_isolation`, `test_live_qdrant_and_fastembed_roundtrip`, `test_live_ollama_generation_and_structured_json`, `test_live_postgres_reference_aware_reclamation`). They were exercised earlier in this same session under the Phase 9B audit with `RUN_LIVE_INFRA_TESTS=1` and passed (10/10 including non-live siblings); in Phase 9C they are classified **SKIPPED**, not passed.

Warnings: the anyio `BlockingPortal` deprecation and the qdrant-client server-version warning (both pre-existing, non-fatal).

Required minimum scenarios from section 13: five demo logins, unknown demo rejection, no role escalation, JWT revocation after logout, logout, research isolation, hospital-admin escalation blocked, unlinked document restriction, audit-log roles, storage readiness, security headers, and existing RAG/HITL tests (full suite) are all covered and passing.

---

## 15. Remaining risks

1. **Public demo identities:** anyone can select the administrative demo personas. This is the explicit product decision; it requires synthetic data only and a disposable database. Irreversible patient deletion is disabled, but document deletion and audit/user listings remain reachable.
2. **Shared demo password:** persona emails are barred from password login, but the accounts still exist with a seeded password. The block is derived from `DEMO_PERSONAS`, so it follows any email mapping change.
3. **Render persistence:** configuration is corrected, but no disk exists yet; `plan: free` cannot attach one. Until then `/health/ready` will correctly report storage DOWN in production.
4. **Per-process rate limiting and OTP/job state:** multi-replica deployments weaken limits and break OTP verification (OTP is no longer a product path). Use one instance for the demo.
5. **In-process job executor:** no drain on shutdown; a deploy can interrupt a job (lease recovery handles it). A distributed queue is needed for horizontal scaling.
6. **Refresh-token rotation** is still not implemented; a stolen refresh token lives up to 7 days unless the session is revoked.
7. **Access token in localStorage** with no CSP on the Vercel-hosted frontend (the CSP added here applies to nginx; Vercel headers are configured in the dashboard/vercel.json and need an external step).
8. **Prompt injection:** document content is delimited and the system prompt instructs the model to ignore embedded commands, but no output-side enforcement exists.
9. **Backups:** no automation exists in the repository; the plan depends on managed-service configuration.
10. **External configuration unverified:** Vercel project settings, Render disk/plan, Neon SSL/PITR/pooling, Qdrant Cloud, Gemini, and deployed nginx behavior.

---

## 16. External deployment prerequisites

1. **Render:** an instance type that supports disks; attach the `/var/data` disk; confirm `STORAGE_MODE=persistent` and `STORAGE_LOCAL_PATH=/var/data/patient360_documents`; keep `--workers 1` for the demo; set `TRUSTED_PROXY_IPS` if per-client limits are desired (Render proxy ranges are not stable) or accept one shared bucket.
2. **Demo data:** seed the synthetic cohort into the demo database with `scripts/seed_demo_data.py` using a non-production `ENVIRONMENT` against the demo database (the seeder intentionally refuses production). The demo login provisions personas but does not create patients.
3. **Demo flag:** `DEMO_ACCOUNTS_ENABLED=true` on the demo only; `DEMO_MODE=false`, `DEBUG=false`, `EXPOSE_DEV_OTP=false` in production.
4. **Neon:** TLS-enforcing connection string (`sslmode=require`), pooling mode chosen for the 5+10 pool, PITR/backup settings, and a migration strategy (the Render start command runs `alembic upgrade head`).
5. **Qdrant Cloud:** HTTPS URL + API key; collection `patient360_chunks` created (384-dim, Cosine) with payload indexes.
6. **Gemini:** API key, model, quota, and timeout review; no paid calls were made here.
7. **Vercel:** root directory `frontend`, build `npm run build`, output `dist`, and either the existing `/api` rewrites or `VITE_API_URL` (not both inconsistently); add CSP/HSTS headers in Vercel configuration.
8. **Email:** none required for the demo; OTP is out of scope.
9. **OCR:** Render's native Python runtime has no Tesseract. Use the provided Docker image (`deployment/docker/backend.Dockerfile` installs `tesseract-ocr`) if scanned-PDF OCR is required; otherwise OCR degrades safely with a human-verification flag.
10. **Backups:** configure Neon PITR/dumps, Render disk snapshots, Qdrant snapshots, and an encrypted offsite copy; schedule a restore drill.

---

## 17. Git safety confirmation

- Branch remains `main`; HEAD remains `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`.
- No staged files, no commits, no pushes, no deployments, no staging.
- All pre-existing Phase 9A/9A.1/9A.2/9A.3/9B modifications and untracked reports are preserved; no user change was discarded.
- New file in this phase: `PHASE_9C_DEMO_FIRST_REMEDIATION_REPORT.md` (plus the new test module `tests/integration/test_phase9c_remediation.py`).
- Modified files are listed in section 3. The Phase 9B report was only appended to (its original content is intact) to record the H-3 status update requested by the product owner.
- Final `git status --short` was captured after writing this report.

---

## Final verdict

**CONDITIONALLY READY**

Application code is ready for a controlled demo-first staging configuration: the confirmed application findings (research isolation, privilege escalation, document ownership, audit-log roles) are fixed and tested, the full local verification is green, and the demo authentication is fixed-identity, rate-limited and revocation-aware. Remaining conditions are external/operational: the Render persistent disk (and supporting plan), the seeded synthetic demo database, deployment-level security headers, backups, and the documented single-instance/per-process limitations. Deployment readiness is not claimed on the strength of local tests alone.
