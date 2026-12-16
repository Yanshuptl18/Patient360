# Patient360 Phase 9B — Independent Production Security & Deployment Readiness Audit

**Date:** 2026-12-16
**Project directory:** `E:\project\Patient360`
**Repository:** `https://github.com/Yanshuptl18/Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`
**Mode:** Read-only audit. No source change, no test change, no migration executed, no secret read, no commit, no push, no deployment.

---

## 1. Executive summary

Patient360's application code is, on the whole, substantially more defensible than a typical early-stage clinical RAG platform: authentication binds access and refresh tokens to a shared session id with server-side revocation, every patient-scoped route I followed reached a SQL-level permission check, retrieval results are revalidated against SQL before entering prompts or citations, document binaries are content-addressed and reclaimed only when unreferenced, and background jobs use a database-backed active-job lock with leases and heartbeats.

The production deployment picture is weaker than the code picture. Independently verified blockers:

1. **HIGH (confirmed) — Research endpoints have no patient authorization.** `/api/v1/research/*` only requires a logged-in user. `list_studies` returns every study in the database (derived from other patients' documents), `get_study` returns any study by id, and `extract/{document_id}` loads any non-deleted document by id and extracts content-derived metadata from its chunks, with no `check_user_patient_access` call anywhere in the research stack. This directly violates the requirement that Patient A cannot access Patient B's research evidence.
2. **HIGH (confirmed) — The Render blueprint stores uploaded PDFs on ephemeral disk.** `render.yaml` sets `STORAGE_MODE=ephemeral` and `STORAGE_LOCAL_PATH=/tmp/patient360_documents`. Uploaded binaries are lost on every restart/redeploy; downloads then return `FILE_MISSING`. The readiness probe reports ephemeral storage as merely "writable", so this failure is not signalled by `/health/ready`.
3. **HIGH (confirmed) — OTP login/registration is unusable in production.** `_ensure_otp_available()` returns 503 in production because no email delivery provider exists. Password login still works, but any OTP-based onboarding is a deployment blocker as the task defines it.

Additional notable gaps: per-process rate limiting and OTP state, no refresh-token rotation, access tokens in `localStorage` without a CSP, unowned documents when `patient_id` is omitted, a `require_role(["admin","hospital_admin"])` call that actually denies `hospital_admin`, weak default credentials in the production Compose file, and no operational backup automation.

**Final verdict: NOT READY** (see section 17).

---

## 2. Scope and safety confirmation

- Read-only: no application source, test, migration, `.env`, or credential was modified. The only file created is this report.
- No migration was created or executed. No database was altered. `alembic heads`, `alembic history`, `alembic current`, `alembic check` and a failed offline `--sql` render were run; none mutated data.
- No secret value was read or printed. Only `.env.example` (placeholders) was inspected; `.env` is git-ignored and was not opened.
- No commit, stage, push, deploy, or destructive Git command was used.
- No Docker container was started, stopped, or recreated. The live tests ran against already-running local services.
- Synthetic data only: the test suite uses its own synthetic fixtures.
- `alembic check` could not complete (see section 10) and dependency/cloud items that need external accounts are marked UNVERIFIED.

---

## 3. Initial Git baseline

| Item | Value |
| :--- | :--- |
| Branch | `main` |
| HEAD | `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` |
| HEAD subject | `1018b8c Merge verified Patient360 security and reliability improvements` |
| Staged files | 0 (`git diff --cached` empty) |
| Modified tracked files | 27 (the Phase 9A/9A.1/9A.2/9A.3 working tree) |
| Untracked code/test/migration files | 9 (2 Alembic revisions, revocation + rate-limit modules, token-revocation model, 4 test modules) |
| Untracked reports | 16 pre-existing Phase reports (none overwritten) |
| New commits since expected HEAD | None |

Modified tracked files: `.env.example`, `backend/api/deps.py`, `backend/api/v1/auth.py`, `backend/api/v1/documents.py`, `backend/api/v1/rag.py`, `backend/core/config.py`, `backend/core/exceptions.py`, `backend/core/security.py`, `backend/documents/service.py`, `backend/documents/storage.py`, `backend/ingestion/service.py`, `backend/jobs/service.py`, `backend/main.py`, `backend/models/__init__.py`, `backend/models/job.py`, `backend/patients/deletion.py`, `backend/retrieval/service.py`, `backend/schemas/auth.py`, `deployment/docker-compose.prod.yml`, `deployment/nginx/nginx.conf`, `frontend/src/__tests__/api.test.ts`, `frontend/src/features/auth/AuthContext.tsx`, `frontend/src/services/api.ts`, `render.yaml`, `tests/conftest.py`, `tests/integration/test_neon_postgres_compatibility.py`, `tests/unit/test_security.py`.

---

## 4. Previous phase claims independently verified

| Claim (source report) | Independent check | Result |
| :--- | :--- | :--- |
| Retrieval results are revalidated against SQL before prompt/citations (9A.3) | Read `backend/retrieval/service.py:72-126,175-186`; SQL join requires live `Document`, matching patient, matching `(chunk_id, document_id)`; fails closed on `SQLAlchemyError` or missing session | **CONFIRMED** |
| Logout revocation is fail-closed (9A.1/9A.3) | `backend/auth/revocation.py:26-65` raises 503 `REVOCATION_UNAVAILABLE` on DB error; `backend/api/v1/auth.py:345-395` only reports `LOGGED_OUT` after revocation | **CONFIRMED** |
| Access and refresh tokens share `sid`; logout revokes session (9A.3) | `backend/core/security.py:27-72`; `auth.py:228-230,286-288,328-334,357-367`; `deps.py:45-47`; `revocation.py:104-112,131-133` | **CONFIRMED** |
| Refresh token is never stored by the frontend (9A.3) | `frontend/src/features/auth/AuthContext.tsx` stores only `patient360_access_token`; no refresh token in `localStorage`; `api.ts` dispatches `patient360:auth-expired` on 401 | **CONFIRMED** |
| XFF is trusted only from `TRUSTED_PROXY_IPS` (9A.3) | `backend/core/rate_limit.py:110-138`: direct peer must be trusted, right-most untrusted hop chosen, malformed entries skipped | **CONFIRMED** |
| Bounded upload read + safe `Content-Disposition` (9A.3) | `backend/api/v1/documents.py:44-73,94-101`: 1 MiB chunks, limit enforced from the stream, `file.close()` in `finally`, CR/LF/quote/backslash/slash stripped, RFC 5987 filename | **CONFIRMED** |
| Reference-aware binary reclamation (9A.2) | `backend/documents/service.py:71-120,257-298`; `backend/patients/deletion.py:51-53,86-100`; live reclamation test passed locally | **CONFIRMED** |
| Job duplicate prevention is database-backed (9A.3) | `backend/jobs/service.py:168-253,291-415`; unique `active_document_id` index in `alembic/versions/3f7a9c1d2e40...`; atomic conditional UPDATE claim | **CONFIRMED (single-process tests)** |
| Single Alembic head (9A.3) | `alembic heads` → `3f7a9c1d2e40 (head)`; `alembic history` → one linear chain of 5 revisions | **CONFIRMED** |
| Full suite passes (9A.3: 303 collected / 299 passed / 4 skipped) | Re-ran independently: exit 0; 303 collected; 299 passed; 4 skipped (live-gated); with `RUN_LIVE_INFRA_TESTS=1` the live subset passed 10/10 | **CONFIRMED** |
| Ruff/MyPy clean (9A.3) | `ruff check . --no-cache` → all checks passed (exit 0); `mypy backend` → no issues in 100 source files (exit 0) | **CONFIRMED** |
| Frontend type-check/tests/build (9A.3) | `npm run type-check` exit 0; `npm test` 8 files / 24 tests passed; `npm run build` exit 0 | **CONFIRMED** |
| `alembic check` clean (9A.3) | Could not be reproduced read-only in this phase; the local dev DB is at `81482697eea8`, three revisions behind head | **UNVERIFIED (see section 10)** |
| Production readiness | Direct inspection of `render.yaml`, `vercel.json`, Compose, and nginx surfaced blockers the local suite cannot see | **NOT CONFIRMED** |

The reports were treated as leads only; every row above was re-derived from code or a fresh command.

---

## 5. Authentication audit

### What is correct
- JWT algorithm is pinned on both encode and decode (`HS256` from settings; `jwt.decode(..., algorithms=[settings.ALGORITHM])`), so `alg=none`/algorithm confusion is rejected (`backend/core/security.py:80-90`).
- Token-type enforcement is consistent: protected routes decode with `expected_type="access"` (`deps.py:45`), `/refresh` with `"refresh"` (`auth.py:316`), `/metrics` with `"access"` (`main.py:157`).
- Decoder errors are normalized; PyJWT internals are not echoed (`security.py:86-93`).
- Every authenticated request checks both `jti` and shared `sid` against the durable revocation table (`deps.py:46-47`, `revocation.py:131-133`). Revocation is DB-backed, not in-memory.
- Logout records the access-token `jti`, the refresh-token `jti` (when supplied and same subject), and the session `sid`; duplicate inserts are tolerated; a persistence failure produces a controlled 503 instead of a false success (`auth.py:345-395`, `revocation.py:26-65`).
- Refresh preserves the original `sid`, so a refresh racing a logout mints a token that is immediately rejected (`auth.py:328-334`).
- The user is always reloaded from the database; the token's `role` claim is not used for authorization, preventing role forgery via a stale token (`deps.py:49-59`).
- Production settings reject default/insecure secrets, `DEBUG`, demo mode, exposed OTP, dev fallbacks, SQLite, missing Qdrant credentials, non-HTTPS CORS origins, mock LLM and non-persistent `/var/data` storage (`backend/core/config.py:113-191`).
- Access token 30 min, refresh token 7 days (`config.py:46-47`).

### Findings

**AUTH-1 (MEDIUM, confirmed) — No refresh-token rotation.**
`/auth/refresh` returns the same refresh token it received (`backend/api/v1/auth.py:336-342`). A stolen refresh token stays valid for its full 7-day life unless the session is logged out. *Impact:* long-lived token replay. *Remediation:* rotate refresh tokens on use, revoke the old `jti`, and bind rotation to `sid`.

**AUTH-2 (MEDIUM, confirmed) — OTP state is in-process.**
`OTP_REGISTRY` / `OTP_RATE_LIMITS` are module-level dicts (`auth.py:54-63`). With more than one worker or replica, requesting an OTP on one instance and verifying on another always fails, and the dictionaries are unbounded. *Remediation:* store OTP challenges and counters in the database or a shared cache with TTL and per-IP limits.

**AUTH-3 (LOW, confirmed) — JWT lacks `aud`, `iss`, and `nbf`.**
Tokens are only bound to `sub/type/jti/sid/exp/iat` (`security.py:39-47`). Cross-service token confusion is not currently possible (single audience), but explicit claims are cheap defense-in-depth.

**AUTH-4 (LOW, confirmed) — Revocation-check DB failures surface as HTTP 500.**
`get_current_user` lets `SQLAlchemyError` propagate from the revocation query. It fails closed (request denied), which is correct, but a 503 would be a cleaner operational signal than a 500.

**AUTH-5 (INFORMATIONAL, confirmed) — Password login has no account-lockout beyond the per-process sliding window** (`auth.py:262-267`), which resets on restart and is not shared between processes.

---

## 6. Authorization matrix

`AuthN` = authenticated user; `Patient perm` = `check_user_patient_access` level enforced in the service/route; `Ownership` = per-object validation. All paths are under `/api/v1`.

| Method | Endpoint | AuthN | Required permission | Ownership validation | Result | Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| POST | `/auth/otp/request` | No | public, per-email in-memory limit | n/a | PASS WITH LIMITATIONS | `auth.py:90-159` |
| POST | `/auth/otp/verify` | No | public registration limited to reviewer/researcher/patient | n/a | PASS WITH LIMITATIONS | `auth.py:162-249` |
| POST | `/auth/login` | No | rate limited | n/a | PASS | `auth.py:252-307` |
| POST | `/auth/refresh` | Refresh token | token type + revocation | session `sid` | PASS (no rotation) | `auth.py:310-342` |
| POST | `/auth/logout` | Access token | authenticated | own token/session | PASS | `auth.py:345-395` |
| GET | `/auth/me` | Access token | authenticated | self | PASS | `auth.py:398-403` |
| GET | `/auth/users` | Access token | admin (hospital_admin also passes) | n/a | PASS WITH LIMITATIONS | `auth.py:406-413`, `deps.py:66-83` |
| POST | `/auth/users` | Access token | admin (hospital_admin also passes; arbitrary role incl. admin accepted) | n/a | **FAIL (MEDIUM)** | `auth.py:416-433`, `schemas/auth.py:9-30` |
| POST | `/auth/seed-demo-users` | No | blocked in production/DEMO_MODE=false | n/a | PASS | `auth.py:436-447` |
| GET | `/auth/demo-roles` | No | empty list in production | n/a | PASS | `auth.py:450-472` |
| POST | `/auth/demo-login` | No | blocked in production | n/a | PASS | `auth.py:475-514` |
| GET | `/auth/audit-logs` | Access token | `require_role(["admin","hospital_admin"])` | n/a | **FAIL (MEDIUM, functional)** | `auth.py:517-530`, `deps.py:66-83` |
| GET | `/patients` | Access token | list filtered by permission | per-row permission join | PASS | `patients.py:29-50`, `patients/service.py:95-135` |
| POST | `/patients` | Access token | admin/reviewer (+hospital_admin shortcut) | creator granted admin | PASS | `patients.py:53-73` |
| GET | `/patients/{id}` | Access token | patient read | patient id | PASS | `patients.py:76-98` |
| POST | `/patients/{id}/permissions` | Access token | patient admin | patient id | PASS WITH LIMITATIONS (level not enum-validated) | `patients.py:101-118`, `patients/service.py:138-169` |
| DELETE | `/patients/{id}` | Access token | admin role | n/a | PASS | `patients.py:121-132` |
| POST | `/documents/upload` | Access token | patient write when linked | patient id | PASS WITH LIMITATIONS (no owner when `patient_id` omitted) | `documents.py:76-123`, `documents/service.py:146-150,224-235` |
| GET | `/documents` | Access token | patient read, or admin sees all | patient id | PASS | `documents.py:126-151` |
| GET | `/documents/{id}` | Access token | patient read | document→patient | PASS | `documents.py:154-162` |
| GET | `/documents/{id}/download` | Access token | patient read | document→patient | PASS | `documents.py:165-197` |
| DELETE | `/documents/{id}` | Access token | patient write | document→patient | PASS | `documents.py:200-209` |
| POST | `/documents/{id}/ingest` | Access token | patient write | document→patient | PASS | `documents.py:212-223`, `ingestion/service.py:97-105` |
| POST | `/documents/{id}/recover` | Access token | patient write | document→patient | PASS | `documents.py:226-237`, `ingestion/service.py:318-320` |
| POST | `/documents/{id}/ingest-async` | Access token | patient write | document→patient | PASS | `documents.py:240-249`, `jobs/service.py:168-189` |
| GET | `/documents/jobs/{job_id}` | Access token | patient read | job→document→patient | PASS | `documents.py:252-260`, `jobs/service.py:418-435` |
| POST | `/documents/jobs/{job_id}/retry` | Access token | patient write | job→document→patient | PASS | `documents.py:263-272`, `jobs/service.py:438-445` |
| GET | `/documents/{id}/chunks` | Access token | patient read | document→patient | PASS | `documents.py:275-294` |
| GET | `/vector/stats` | Access token | none beyond login | n/a | PASS WITH LIMITATIONS (LOW info exposure) | `vector.py:25-39` |
| POST | `/vector/search` | Access token | patient read | patient id | PASS | `vector.py:42-82` |
| POST | `/vector/hybrid-search` | Access token | patient read | patient id | PASS | `vector.py:85-...` |
| POST | `/rag/query` | Access token | rate limit + patient read | patient id | PASS | `rag.py:26-59` |
| POST | `/rag/feedback` | Access token | patient read | patient id | PASS | `rag.py:84-99` |
| GET | `/timeline/patients/{id}` | Access token | patient read | patient id | PASS | `timeline.py:25-45` |
| POST | `/timeline/patients/{id}/extract` | Access token | patient write | patient id | PASS | `timeline.py:60-76` |
| GET | `/timeline/patients/{id}/contradictions` | Access token | patient read | patient id | PASS | `timeline.py:109-123` |
| POST | `/agents/runs` | Access token | patient read | patient id | PASS | `agents/service.py:142-156` |
| GET | `/agents/runs/{run_id}` | Access token | patient read | run→patient | PASS | `agents/service.py:210-222` |
| POST | `/agents/runs/{run_id}/review` | Access token | patient write, patient role prohibited | run→patient | PASS | `agents/service.py:244-266` |
| GET | `/agents/patients/{id}/runs` | Access token | patient read | patient id | PASS | `agents/service.py:226-240` |
| POST | `/research/extract/{document_id}` | Access token | **none beyond login** | **none** | **FAIL (HIGH)** | `research.py:22-42`, `research/service.py:29-108` |
| GET | `/research/studies` | Access token | **none beyond login** | **none (all rows)** | **FAIL (HIGH)** | `research.py:45-59`, `research/service.py:110-129` |
| GET | `/research/studies/{study_id}` | Access token | **none beyond login** | **none** | **FAIL (HIGH)** | `research.py:62-75`, `research/service.py:131-136` |
| POST | `/research/compare` | Access token | **none beyond login** | **none** | **FAIL (HIGH)** | `research.py:78-97`, `research/service.py:138-164` |
| POST | `/research/export` | Access token | **none beyond login** | **none** | **FAIL (HIGH)** | `research.py:100-120`, `research/service.py:166-197` |
| POST | `/evaluation/runs` | Access token | none beyond login | n/a (benchmark data) | PASS WITH LIMITATIONS (LOW) | `evaluation.py:24-45` |
| GET | `/evaluation/runs` | Access token | none beyond login | none | PASS WITH LIMITATIONS (LOW) | `evaluation/service.py:71-74` |
| GET | `/evaluation/runs/{id}` | Access token | none beyond login | none | PASS WITH LIMITATIONS (LOW) | `evaluation/service.py:76-79` |
| GET | `/evaluation/benchmark-dataset` | Access token | none beyond login | n/a | PASS WITH LIMITATIONS (LOW) | `evaluation/service.py:81-87` |
| GET | `/health`, `/health/ready` | No | probe | n/a | PASS (LOW info exposure) | `health.py:168-231` |
| GET | `/health/live`, `/health/release` | No | probe | n/a | PASS (LOW info exposure) | `health.py:234-255` |
| GET | `/metrics` | Prod: token or admin JWT | admin role / metrics token | n/a | PASS | `main.py:138-176` |

**Hospital-tenant isolation** is only as strong as the `user_patient_permissions` model: there is no separate tenant/hospital column on patients, and `admin`/`hospital_admin` are platform-wide by design (`patients/service.py:73-74`). Multi-hospital deployments would need a tenant key. This is a design limitation, not a bug in the current single-tenant deployment.

**Role-list bug (confirmed):** `require_role` takes a `str`, but `/auth/audit-logs` passes a list (`auth.py:520`). `"hospital_admin" == ["admin", "hospital_admin"]` is false, so a hospital administrator is denied audit logs even though the route signature says otherwise. *Remediation:* use `require_roles(["admin", "hospital_admin"])`.

---

## 7. Patient isolation audit

### Enforced (verified by code and by targeted tests)
- Patient details: `/patients/{id}` checks `min_permission="read"` (`patients.py:86`).
- Patient list: SQL join on `user_patient_permissions` for non-admins (`patients/service.py:106-113`).
- Document metadata/download/delete/chunks: `get_document` → `check_user_patient_access` (`documents/service.py:224-235,257-267`).
- Ingestion/recovery/async/retry: write permission (`ingestion/service.py:39-46,97-105`, `jobs/service.py:33-40,418-445`).
- Jobs: `get_ingestion_job` resolves the job's document and enforces patient read/write (`jobs/service.py:418-435`).
- Vector search and hybrid search: patient access check at the route (`vector.py:54,96`), plus a Qdrant payload filter on `patient_id` (`vector/store.py:225-243`) and SQL revalidation (`retrieval/service.py:72-126`).
- RAG query/feedback: patient access (`rag.py:45-50,95-99`).
- Timeline/contradictions: patient access (`timeline.py:45,123`).
- Agent runs and tools: patient access on every read and on review (`agents/service.py:155,221,233,264`; `agents/tools.py:27,62,100,138`).
- Shared binary deletion: deleting one patient's document only unlinks the binary when no active document references the path (`documents/service.py:71-120`). Independently reproduced by `test_cross_patient_identical_content_survives_other_patient_delete` and `test_other_patient_can_download_after_shared_document_delete` (both passed).

### Not enforced

**ISO-1 (HIGH, confirmed) — Research module leaks cross-patient evidence.**
`backend/api/v1/research.py` protects every route only with `get_current_user`. `backend/research/service.py` never calls `check_user_patient_access`:
- `list_studies` (`research/service.py:110-129`) returns every `ResearchStudy` row, including studies extracted from other patients' documents, with optional free-text search over their titles/authors/DOIs.
- `get_study` (`research/service.py:131-136`) returns any study by id.
- `compare_studies` / `export_dossier` (`research/service.py:138-197`) accept arbitrary study ids and return a full comparison/dossier.
- `extract_study_from_document` (`research/service.py:29-108`) loads any non-deleted document by id, reads all its chunks, and extracts/returns study parameters, writing a new study row as a side effect.

*Reproduction:* log in as a user with no permission on patient A; `GET /api/v1/research/studies` returns patient A's studies; take a `document_id` from the response and `POST /api/v1/research/extract/{document_id}` succeeds. *Impact:* cross-patient clinical metadata disclosure and an unauthorized write. *Remediation:* resolve the document's `patient_id` and enforce `check_user_patient_access` in every research route/service method (read for list/get/compare/export; write for extract), and filter `list_studies` by the user's authorized patients.

**ISO-2 (MEDIUM, confirmed) — Documents without a patient are unowned.**
`patient_id` is optional on upload (`documents.py:81`), and `get_document` skips authorization when `doc.patient_id` is falsy (`documents/service.py:231-233`). Any authenticated user who learns the UUID can read/download/ingest/delete an unlinked document. *Remediation:* require `patient_id` for clinical uploads or record an explicit owner and enforce it.

**ISO-3 (LOW, confirmed) — Evaluation runs are global.**
Any authenticated user can list/read all benchmark runs (`evaluation/service.py:71-79`). The dataset is synthetic and contains no patient data, so severity is low; per-user filtering is still preferable.

**ISO-4 (INFORMATIONAL, confirmed) — `/vector/stats`** returns collection counts to any authenticated user (`vector.py:25-39`). No patient content is returned.

### Test evidence
The full suite passed (exit 0), including dedicated isolation tests: `test_cross_patient_document_access_isolation`, `test_rag_cross_patient_authorization_rejected`, `test_patient_isolation_enforcement`, `test_vector_search_patient_isolation_and_rbac`, `test_hybrid_search_cross_patient_rejection`, `test_ingestion_cross_patient_isolation`, `test_timeline_unauthorized_cross_patient_rejection`, `test_agent_approval_gate::test_unauthorized_user_cannot_review_run` (targeted rerun of 6 representative tests: all PASSED). No test exists for research isolation, which is consistent with ISO-1.

---

## 8. RAG and AI safety audit

| Requirement | Result | Evidence |
| :--- | :--- | :--- |
| 1. Deleted documents cannot be retrieved | PASS | SQL revalidation requires `Document.is_deleted == False` (`retrieval/service.py:90-99`); deletion purges chunks and soft-deletes in one commit (`documents/service.py:278-280`); `test_hybrid_retrieval_drops_deleted_stale_and_cross_patient_chunks` passed |
| 2. Cross-patient chunks cannot enter prompts | PASS | Qdrant payload filter (`store.py:225-243`) + SQL patient equality (`retrieval/service.py:95`) |
| 3. Stale Qdrant vectors cannot bypass SQL filtering | PASS | Every RRF candidate is revalidated by `(chunk_id, document_id)` before rerank/prompt (`retrieval/service.py:114-126,185-186`) |
| 4. BM25 results are also SQL-validated | PASS | BM25 output is merged by RRF and the merged list is revalidated (`retrieval/service.py:159-186`) |
| 5. Citations correspond to real, active documents | PASS WITH LIMITATIONS | `CitationVerifier` only maps citations to retrieved chunks and marks mismatches `unsupported` (`rag/citations.py:63-167`); flawed `doc_id` abbreviations can still be matched by substring (`citations.py:89-95`) |
| 6. Unsupported answers abstain | PASS | Zero-evidence path returns an abstention (`rag/service.py:71-110`); abstention phrases detected (`citations.py:16-21,58-61`); system prompt instructs abstention (`rag/prompt.py:12-13`) |
| 7. LLM output is not treated as verified clinical fact | PASS | Clinical disclaimer and emergency banner on every answer (`rag/safety.py:129-151`); citation verification status attached; agent reports require clinician certification (`agents/graph.py:241-243,331-339`) |
| 8. Agent actions cannot bypass human approval | PASS | Graph pauses at the gate (`agents/graph.py:266-267,271-321,432-435`); review requires write access and rejects the patient role (`agents/service.py:258-266`) |
| 9. Prompt injection in uploaded documents cannot override system instructions | PASS WITH LIMITATIONS | Passages are wrapped as `UNTRUSTED_DOCUMENT_CONTENT` and the system prompt says to disregard embedded commands (`rag/prompt.py:7-15,45-49`), but `detect_prompt_injection` is applied only to the user query, never to retrieved document text (`rag/service.py:58-59`; `rag/safety.py:101-114`). This is prompt-level mitigation, not a hard control |
| 10. Tool execution enforces user and patient authorization | PASS | Every agent tool calls `check_user_patient_access` (`agents/tools.py:27,62,100,138`) |

Further observations:
- **RAG-1 (LOW, confirmed):** `sanitize_prompt_input` only strips long delimiter runs; it does not neutralize semantic injection. No output-side check rejects an answer that follows injected document instructions.
- **RAG-2 (INFORMATIONAL, confirmed):** BM25 indexes are in-process memory (`retrieval/service.py:41-70`); a restarted process lazily rehydrates from SQL, so no stale cross-patient data survives (good), but cold-start latency is unmeasured.
- No real LLM was called during this audit (mock/local providers only).

---

## 9. Document storage audit

### Upload
- Size limit: `MAX_UPLOAD_SIZE_MB=25`; enforced from the stream, not from `Content-Length` (`documents.py:59-73,94-100`). PASS.
- PDF validation: magic bytes/content via `validate_pdf_file` before storage (`documents/service.py:137-144`). PASS.
- MIME type: upload is declared `application/pdf`; the stored `mime_type` is `application/pdf` (`documents/service.py:185`). The actual content is validated as PDF, so MIME spoofing is bounded. PASS WITH LIMITATIONS.
- Filename handling: title is sanitized for `Content-Disposition`; physical paths are hash-derived, never user-controlled (`storage.py:35-71`). PASS.
- Temp cleanup: `UploadFile` is closed in `finally` (`documents.py:95-100`); `mkstemp` temp is unlinked on failure (`storage.py:50-66`). PASS.
- Atomic writes: `fsync` + `os.replace` (`storage.py:55-60`). PASS.
- Failure rollback: metadata commit failure reconciles the binary via reference-aware reclamation (`documents/service.py:192-204`). PASS.

### Storage integrity
- Content-addressed `{hash[:2]}/{hash}.pdf` (PASS).
- Reference-aware reclamation (PASS; tests passed).
- PostgreSQL `pg_advisory_xact_lock` for the binary critical section (PASS; `documents/service.py:53-68,93-107`).
- Upload/delete synchronization via the same lock (PASS).
- Cross-patient shared binary safety (PASS; two tests passed).
- Cascade purge: relational commit first, then reclamation (PASS; `patients/deletion.py:68-100`).
- Crash recovery: atomic replace prevents truncated files; disk-only orphans are retained by design (PASS WITH LIMITATIONS).
- Orphan behavior: orphans are never served because metadata is the source of truth (PASS).

### Download
- Authorization via `get_document` (PASS).
- `Content-Disposition` sanitized + RFC 5987 (PASS).
- Unicode filenames preserved through `filename*` (PASS).
- Missing file → 404 `FILE_MISSING`; other `OSError` → 503 `STORAGE_UNAVAILABLE` (PASS; `documents.py:178-191`).

### Production persistence

**STO-1 (HIGH, confirmed) — Render uses ephemeral storage.**
`render.yaml:56-59` sets `STORAGE_MODE=ephemeral` and `STORAGE_LOCAL_PATH=/tmp/patient360_documents`. `/tmp` does not survive restarts or deploys. *Impact:* uploaded PDFs disappear while their metadata/chunks remain in Postgres/Qdrant; downloads fail with `FILE_MISSING`; re-ingestion cannot recover the source. The readiness probe only checks writability and labels ephemeral storage as healthy (`health.py:95-116`). *Required deployment configuration:* attach a Render persistent disk (e.g. mounted at `/var/data`), set `STORAGE_MODE=persistent`, `STORAGE_LOCAL_PATH=/var/data/patient360_documents` (config validation already requires `/var/data/...` for persistent mode), and ensure the disk is available on the chosen Render plan. `deployment/docker-compose.prod.yml` already does the persistent-volume equivalent (`document_prod_storage:/var/data/patient360_documents`).

**STO-2 (MEDIUM, confirmed) — SQLite storage sharing is unsupported across processes** (process-local stripe locks); production must be PostgreSQL, which `render.yaml` and config validation require.

---

## 10. PostgreSQL / Alembic audit

### Revision graph
`alembic heads` → single head `3f7a9c1d2e40`; `alembic history`:
```
9a1b2c3d4e5f -> 3f7a9c1d2e40 (head)  add ingestion job lease and atomic active-job lock
81482697eea8 -> 9a1b2c3d4e5f           add_token_revocations_table
c9d29162d685 -> 81482697eea8           add_ingestion_jobs_table
d676e66d42c9 -> c9d29162d685           add_agent_workflow_runs_table
<base>       -> d676e66d42c9           initial_schema
```
No branch points, no multiple heads.

### `9a1b2c3d4e5f` (token revocations)
- `jti` is the primary key (uniqueness relied on by the `IntegrityError` tolerance), `subject` and `expires_at` indexed, all columns non-nullable (`9a1b2c3d4e5f...:23-43`). Correct for both PostgreSQL and SQLite.
- Downgrade drops indexes then the table. Correct.
- No FK to `users` (deliberate: revocations must outlive user deletion and avoid cascade gaps). Acceptable.

### `3f7a9c1d2e40` (job lease + active lock)
- Adds nullable `active_document_id`, `lease_owner`, `lease_expires_at`.
- Backfill runs BEFORE the unique index is created (order is correct). Legacy duplicate active jobs for one document: newest by `(updated_at DESC, id DESC)` is kept; others are failed with an explanatory message and `active_document_id=NULL`.
- Unique index on a nullable column: multiple NULLs are allowed on PostgreSQL and SQLite, which is exactly the desired semantics (only active jobs hold a value).
- Non-unique index on `lease_expires_at` supports recovery queries.
- Downgrade drops both indexes and all three columns. Correct.
- Raw `sa.text` SELECT/UPDATE is standard SQL and works on both dialects online.

### PostgreSQL-specific behavior
- `pg_advisory_xact_lock` is transaction-scoped and released by the `finally: db.rollback()` (`documents/service.py:56-68,93-107`). Lock ids are stable signed 64-bit values derived from SHA-256. Correct usage.
- Job claim is a single conditional `UPDATE ... WHERE status='queued'` followed by commit (`jobs/service.py:319-345`) - atomic under PostgreSQL READ COMMITTED. The unique index converts a concurrent duplicate claim into `IntegrityError`, which is handled by skipping (`jobs/service.py:335-342`).
- Retry uses `UPDATE ... WHERE status NOT IN ('queued','processing')` and treats zero rows as "another retry won" (`jobs/service.py:457-490`). Correct.
- Connection pooling: `pool_pre_ping=True`, `pool_size=5`, `max_overflow=10`, `pool_recycle=300`, `pool_timeout=10` (`database.py:46-51`). Reasonable for Neon; note that 4 executor threads plus heartbeat threads each borrow connections briefly, and there is no statement timeout.

### Findings
**PG-1 (MEDIUM, confirmed) — `alembic check` cannot be completed in this read-only phase.**
`alembic current` against the local dev database reports `81482697eea8` (three revisions behind head). `alembic check` therefore exits non-zero with `Target database is not up to date.` An offline `alembic upgrade head --sql` also fails because the initial migration calls `sa.inspect(bind)` (`d676e66d42c9_initial_schema.py:24`), which is not available on a mock connection. Since this phase prohibits executing migrations, SQLAlchemy-metadata↔database parity is **UNVERIFIED** here. *Remediation for the next phase:* on an isolated synthetic database, run `upgrade head`, `alembic check`, `downgrade -1`, `upgrade head`.

**PG-2 (INFORMATIONAL, confirmed) — Deployment runs migrations automatically**: `render.yaml:23` and the backend Dockerfile run `alembic upgrade head` before uvicorn. With a single Render instance this is safe, but with multiple instances they race (Alembic has no advisory lock around the migration itself).

**PG-3 (LOW, confirmed) — No statement/connection timeout** is configured on the engine; a hung query can hold a pooled connection until `pool_timeout`.

SQLite results are not treated as proof of PostgreSQL behavior: the PG-specific claims above rest on code review of the lock/UPDATE semantics, plus the local live PostgreSQL tests that passed.

---

## 11. Background job audit

| Requirement | Result | Evidence |
| :--- | :--- | :--- |
| Database-backed duplicate prevention | PASS | Unique `active_document_id` (`models/job.py`, migration `3f7a9c1d2e40`) |
| Atomic claiming | PASS | Conditional UPDATE on `status='queued'` (`jobs/service.py:319-345`) |
| Unique active-document constraint | PASS | Enforced by DB; unit test `test_only_one_active_job_per_document_is_enforced_by_database` passed in the full suite |
| Lease ownership | PASS | `lease_owner`, owner-scoped renew (`jobs/service.py:233-253`) |
| Heartbeat | PASS | Daemon thread renews every `INGESTION_JOB_HEARTBEAT_SECONDS`, stops on lease loss (`jobs/service.py:256-288`) |
| Lease expiration | PASS | Recovery fails only expired leases (`jobs/service.py:74-95`) |
| Crashed-worker recovery | PASS | Lease-aware recovery at startup and per-document (`main.py:48-61`, `jobs/service.py:55-145`) |
| Concurrent retries | PASS | Atomic transition + `IntegrityError` reconciliation (`jobs/service.py:455-490`) |
| Duplicate dispatch | PASS | Second executor task finds the job non-queued and returns (`jobs/service.py:343-345`) |
| Permission enforcement | PASS | Write access for enqueue/recover/ingest/retry (`jobs/service.py:33-40,184,445`; `ingestion/service.py:39-46,105,320`) |
| Missing-user behavior | PASS | Job moved to `dead_letter` with a clear message (`jobs/service.py:302-312`) |
| Shutdown behavior | **PASS WITH LIMITATIONS** | No drain/join of `_job_executor` or heartbeat threads during lifespan shutdown (`main.py:63-64`, `jobs/service.py:28`); interrupted jobs rely on lease expiry + retry |

**What the tests prove:** sequential correctness and single-process, separate-session behavior (the job tests use distinct SQLAlchemy sessions and real DB constraints). They do **not** prove multi-process races; that guarantee rests on the unique index and conditional UPDATEs.

**Suitability:**
- One worker: suitable.
- Multiple workers in one process: the DB lock prevents double claims; the in-process executor is shared, so it is suitable.
- Multiple backend processes / Render replicas: claiming and duplicate prevention remain DB-safe, but the executor is in-process only, heartbeats are per-process, and a deploy kills in-flight jobs (no drain). A distributed queue (e.g. Celery/RQ/Arq) becomes necessary when you need at-least-once delivery, retries across restarts, or horizontal scaling without relying on lease expiry.

**JOB-1 (MEDIUM, confirmed) — No graceful executor shutdown/drain.**
**JOB-2 (LOW, confirmed) — `recover_stale_jobs` selects then updates without row locking**; two concurrent recoveries can both process the same rows, which is idempotent but noisy.

---

## 12. Rate-limiting audit

- Trusted-proxy logic is correct (`rate_limit.py:110-138`): XFF is ignored unless the direct peer is trusted; the right-most untrusted hop is chosen; `X-Real-IP` is never used; invalid entries are skipped; no trusted networks means the socket peer is used.
- Login (`auth.py:262-267`) and RAG (`rag.py:37-42`) are limited; OTP has its own per-email in-memory limit.
- **RL-1 (MEDIUM, confirmed) — Per-process state.** The sliding window lives in process memory (`rate_limit.py:27-80`). With N workers/replicas the effective limit is N× configured. `render.yaml:23` runs `--workers 1` on a single instance, which currently keeps it effective, but any scale-out silently weakens it. `render.yaml` documents that Render's proxy addresses are not stable, so leaving `TRUSTED_PROXY_IPS` empty collapses all clients into one bucket; `.env.example` and the Compose file document the alternatives. *Production requirement:* keep one worker/instance, set `TRUSTED_PROXY_IPS` to the actual ingress CIDR, and move to Redis/API-gateway limiting before scaling out.
- The in-memory limiter is thread-safe and bounds tracked keys (`_MAX_TRACKED_KEYS_PER_SCOPE = 50_000`).

---

## 13. Frontend security audit

- **Token storage:** access token only, in `localStorage` (`AuthContext.tsx:24`, `api.ts:66`). No refresh token is persisted (verified). localStorage is readable by any XSS; acceptable for a SPA only with strong CSP and short token lifetime (30 min here).
- **Logout:** fires server revocation before clearing local state; local logout succeeds even if the network call fails (`AuthContext.tsx:150-162`).
- **Expired session:** a 401 dispatches `patient360:auth-expired`, which clears token and user (`api.ts:146-151,193-198`; `AuthContext.tsx:63-67`).
- **Protected UI:** App renders role-specific workspaces conditionally (`App.tsx:360-796`). This is UX only; every route is also enforced server-side, so frontend controls are not the sole authorization mechanism.
- **XSS:** React escapes by default; a scan of `frontend/src` found no `dangerouslySetInnerHTML`, `innerHTML`, `eval`, `new Function`, or `document.write`.
- **Environment exposure:** the only `VITE_` variable used is `VITE_API_URL` (`api.ts:32-33`); no backend secret can reach the bundle.
- **Dependencies:** `npm audit --omit=dev` → 0 production vulnerabilities. Full `npm audit` → 8 (3 critical, 1 high, 4 moderate) in the dev toolchain: `cross-spawn` (critical, Windows command injection), `tinypool` (critical, prototype-pollution→RCE), `esbuild`/`vite`/`vite-node`/`vitest` (moderate, dev-server request exposure), `postcss-selector-parser` (moderate, CPU exhaustion), `semver` (moderate, ReDoS). None ship in the production bundle, but a developer machine or CI runner is exposed. *Remediation:* `npm audit fix`, then plan the Vite 8 upgrade for the esbuild chain.
- **FR-1 (MEDIUM, confirmed) — No CSP/HSTS.** `deployment/nginx/nginx.conf:30-35` sets `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, and an obsolete `X-XSS-Protection`, but no `Content-Security-Policy` and no `Strict-Transport-Security`.
- **FR-2 (LOW, confirmed) — ErrorBoundary renders raw `error.message`** to the user (`ErrorBoundary.tsx:56-60`), which can expose internal details.
- **FR-3 (LOW, confirmed) — Vercel rewrites and `VITE_API_URL` are two parallel routing mechanisms** (`frontend/vercel.json`, `api.ts:32-33`). If both are set they must agree, or requests will go to an unexpected host.

---

## 14. Infrastructure / deployment audit

### Vercel
- `frontend/vercel.json`: framework `vite`, `npm run build`, output `dist`, SPA fallback, `/api/*`, `/health*`, `/docs`, `/openapi.json` rewritten to `https://patient360-backend.onrender.com`. Valid YAML/JSON and coherent. PASS.
- Root directory and environment variables are dashboard settings and were not available: **UNVERIFIED**.
- Duplicate configuration risk: the `vercel.json` rewrites assume an empty `VITE_API_URL`. If `VITE_API_URL` is set, the frontend calls the backend directly and CORS must allow the Vercel origin (it is validated in production settings). LOW.

### Render
- Runtime: native Python 3.11 (`render.yaml:18`), start command `alembic upgrade head && exec uvicorn ... --workers 1` (`render.yaml:23`), health check `/api/v1/health/ready` (`render.yaml:24`).
- **STO-1 (HIGH): ephemeral `/tmp` storage** (section 9).
- **OCR-1 (MEDIUM, confirmed): no Tesseract on the native Python runtime.** The backend Dockerfile installs `tesseract-ocr` (`deployment/docker/backend.Dockerfile:27-31`), but `render.yaml` does not use that image. `ocr.py` degrades safely (returns empty text with `requires_human_verification=True`, `ocr.py:169-184`), and `/health/release` exposes `ocr_tesseract_available` (`health.py:254`). Scanned PDFs will ingest with no text on Render. *Remediation:* deploy via the Docker image or a Render Docker runtime.
- `SECRET_KEY` and `METRICS_AUTH_TOKEN` are generated by Render; `DATABASE_URL`, `QDRANT_URL/API_KEY`, CORS, `GEMINI_API_KEY`, `TRUSTED_PROXY_IPS` are `sync: false` (operator-supplied). PASS.
- Memory/timeout assumptions for the free plan are not verifiable from the repo: **UNVERIFIED**.

### Neon
- Production requires a PostgreSQL URL (`config.py:134-135`); `pool_pre_ping`, recycling and bounded pool are set (`database.py:46-51`). SSL is not explicitly forced in code - it depends on the Neon URL (`sslmode=require` in the connection string) and is not validated. **PG-4 (LOW, confirmed): production does not reject a non-TLS PostgreSQL URL.** Migrations run on deploy (PG-2). Connection-pool sizing vs. Neon limits: **UNVERIFIED**.

### Qdrant Cloud
- `QDRANT_URL` + `QDRANT_API_KEY` required in production (`config.py:136-137`); collection is created on first use in dev, but in production a missing collection fails loudly (`vector/store.py:132-138`); connection failure blocks startup rather than falling back (`vector/store.py:90-107`); collection stats drive readiness (`health.py:39-53`).
- **QD-1 (MEDIUM, confirmed): the URL scheme is not enforced as HTTPS.** An `http://` Qdrant Cloud URL would send the API key in cleartext. *Remediation:* reject non-`https` schemes for remote Qdrant in production.
- Collection name `patient360_chunks`, 384 dimensions, Cosine distance (`vector/store.py:59,123-166`) match the FastEmbed model configuration. PASS.

### Gemini
- Provider is configuration-driven (`config.py:69-78`); production rejects `mock` and requires `GEMINI_API_KEY` (`config.py:181-188`). Health check is cached 30 s (`health.py:119-139`). Timeouts/error mapping were reviewed at the gateway level (`rag/llm.py`); no paid call was made during this audit, so live behavior is **UNVERIFIED**.

### OTP email
- **OTP-1 (HIGH, confirmed) — No production email provider.** `_ensure_otp_available()` returns 503 in production (`auth.py:77-87`), and the OTP code is only returned to the client in non-production (`auth.py:66-74,154-159`). OTP login and public registration are therefore unusable in production. Password login and admin-created accounts still work. *Remediation:* integrate a transactional email provider (or send OTP through a verified SMS provider) and remove the production guard.

### OCR
- See OCR-1. Failure is handled safely (no fabricated text, flagged for human verification).

---

## 15. Observability audit

- **Health/readiness:** `/health`, `/health/ready`, `/health/live`, `/health/release` and the root aliases exist. The readiness payload distinguishes `database`, `vector_store`, `storage`, `llm_provider`, and `ingestion_queue` with per-component status, latency, and message, returning 503 for `DEGRADED`/`UNHEALTHY` (`health.py:168-231`). An operator can therefore distinguish app-running, DB-down, Qdrant-down, LLM-down, storage-down, and dead-letter jobs (queue message reports dead-letter count).
- **OCR visibility:** only via `/health/release` (`ocr_tesseract_available`), not the readiness payload. LOW.
- **Logging:** structured formatter + PHI/secret sanitizing filter (`core/logging.py:10-59`), and audit details are sanitized (`audit/sanitizer.py`). No PHI, credentials, or tokens were observed in health responses.
- **Metrics:** Prometheus endpoint is token- or admin-JWT-protected in production (`main.py:144-175`), open in development.
- **Gaps (MEDIUM):** no alerting/backup monitoring in the repo; health endpoints are unauthenticated (normal for probes) and disclose provider/model/storage/backend names (`health.py:240-255`) - no PHI, but useful reconnaissance (LOW). Background-job failures are visible only through job status/dead-letter counts, not through metrics or alerts.

---

## 16. Automated test results

All commands run from `E:\project\Patient360` with `.\.venv\Scripts\python.exe` (Python 3.11) unless noted.

| Check | Command | Exit | Result |
| :--- | :--- | :--- | :--- |
| Ruff | `python -m ruff check . --no-cache` | 0 | All checks passed |
| MyPy | `python -m mypy backend --cache-dir <temp>` | 0 | Success: no issues found in 100 source files |
| Backend tests (offline) | `python -m pytest tests -q` | 0 | 303 collected; **299 passed; 4 skipped** |
| Live-gated tests | `RUN_LIVE_INFRA_TESTS=1 pytest tests/integration/test_phase2_live_infra.py tests/integration/test_phase3_live_services.py tests/integration/test_phase9a2_storage_integrity.py::test_live_postgres_reference_aware_reclamation` | 0 | **10 passed** (including the 4 tests skipped offline) |
| Targeted isolation tests | 6 cross-patient/shared-binary tests | 0 | All 6 passed |
| pip dependency check | `python -m pip check` | 0 | No broken requirements |
| Frontend type-check | `npm run type-check` (frontend) | 0 | 0 errors |
| Frontend tests | `npm test` (frontend) | 0 | 8 files, 24 tests passed |
| Frontend build | `npm run build` (frontend) | 0 | Success (JS 409.36 kB, gzip 93.46 kB; CSS 37.92 kB) |
| npm audit (prod) | `npm audit --omit=dev --json` | 0 | 0 vulnerabilities |
| npm audit (all) | `npm audit --json` | 1 | 8 vulnerabilities: 3 critical, 1 high, 4 moderate (dev toolchain) |
| Alembic heads | `python -m alembic heads` | 0 | `3f7a9c1d2e40 (head)` |
| Alembic history | `python -m alembic history` | 0 | 5 revisions, linear |
| Alembic current | `python -m alembic current` | 0 | `81482697eea8` (local DB behind head) |
| Alembic check | `python -m alembic check` | non-zero | **FAILED**: "Target database is not up to date." - UNVERIFIED parity (no migrations may be executed in this phase) |
| Alembic offline SQL | `python -m alembic upgrade head --sql` | 1 | Not supported: initial migration calls `sa.inspect(bind)` |

Classification of the 4 offline skips: they were exercised separately with `RUN_LIVE_INFRA_TESTS=1` against the already-running local services and all **PASSED** (`test_live_postgres_connectivity_and_crud_isolation`, `test_live_qdrant_and_fastembed_roundtrip`, `test_live_ollama_generation_and_structured_json`, `test_live_postgres_reference_aware_reclamation`). Nothing was modified in the containers.

Warnings observed: `anyio.abc.BlockingPortal` deprecation (Starlette TestClient) and the qdrant-client "Failed to obtain server version" compatibility warning. Both are pre-existing and non-fatal.

---

## 17. Production readiness scorecard

| Category | Rating | Evidence and remaining risk |
| :--- | :--- | :--- |
| Authentication | PASS WITH LIMITATIONS | Strong JWT/revocation/session design verified; refresh rotation absent; OTP state in-process; `aud/iss` missing |
| Authorization | FAIL | Broad patient checks verified, but the research endpoints have none (ISO-1), and `/auth/audit-logs` denies `hospital_admin` due to a list passed to `require_role` |
| Patient data isolation | FAIL | Document/RAG/vector/timeline/agent/job isolation verified; research evidence is cross-patient accessible and unlinked documents are unowned |
| RAG security | PASS WITH LIMITATIONS | SQL revalidation, patient filters, abstention, citations, disclaimers and HITL verified; document-borne prompt injection is mitigated only by prompt wording |
| Document storage | PASS WITH LIMITATIONS | Content addressing, locks, reclamation and atomic writes verified; production persistence is currently ephemeral on Render; SQLite multi-process sharing unsupported |
| Upload/download security | PASS | Streamed size enforcement, PDF validation, temp cleanup, header sanitization, storage error mapping |
| PostgreSQL integrity | PASS WITH LIMITATIONS | Single head, linear chain, PG-correct locks/conditional updates/pooling reviewed; metadata parity UNVERIFIED read-only; no TLS URL enforcement |
| Background job reliability | PASS WITH LIMITATIONS | DB lock, atomic claim, lease/heartbeat/recovery/retry/permissions verified; no shutdown drain; distributed queue needed for replicas |
| Rate limiting | PASS WITH LIMITATIONS | Proxy handling correct; state is per-process and OTP state is in-memory |
| Frontend security | PASS WITH LIMITATIONS | No refresh token stored, no unsafe HTML, no secret-bearing VITE vars, prod deps clean; localStorage token, no CSP/HSTS, vulnerable dev toolchain |
| Infrastructure configuration | FAIL | Render ephemeral storage, missing OTP email provider, Tesseract absent on Render native runtime, weak Compose defaults |
| Observability | PASS WITH LIMITATIONS | Component-level readiness, sanitized logs, protected metrics; no alerting/backup monitoring, OCR only in release info |
| Backup and recovery | UNVERIFIED | No backup/restore automation in the repo; Neon/Qdrant Cloud/Render managed backup settings require external account access to confirm |
| External service connectivity | UNVERIFIED | No external credentials were used; Vercel/Render/Neon/Qdrant Cloud/Gemini/email provider behavior cannot be tested from this audit; local PG/Qdrant/Ollama were verified live |

No numerical score is assigned.

---

## 18. Critical blockers

None confirmed. No CRITICAL-severity application finding was demonstrated: cross-patient access is blocked on the document/RAG/vector/timeline/agent/job paths, and no authentication bypass or unauthenticated administrative access was found.

---

## 19. High-priority blockers

**H-1 (HIGH, confirmed) — Research module bypasses patient authorization.**
- Files: `backend/api/v1/research.py:22-120`, `backend/research/service.py:29-197`.
- Evidence: routes depend only on `get_current_user`; the service queries `ResearchStudy` and `Document` by id with no permission check; `list_studies` returns all rows.
- Reproduction: authenticate as a user with no permission on a patient; `GET /api/v1/research/studies` returns that patient's studies; `POST /api/v1/research/extract/{document_id}` succeeds for a document id from the response.
- Impact: cross-patient clinical metadata disclosure and unauthorized writes; violates the patient-isolation requirement.
- Remediation: enforce `check_user_patient_access` (read/write as appropriate) in every research route/service method, filter listings by authorized patients, and add cross-patient regression tests.

**H-2 (HIGH, confirmed) — Render deployment loses uploaded documents.**
- File: `render.yaml:56-59` (`STORAGE_MODE=ephemeral`, `/tmp/patient360_documents`).
- Evidence: `/tmp` is not durable; `health.py:95-116` treats ephemeral storage as healthy.
- Impact: PDFs are lost on restart/redeploy; downloads fail; source files cannot be re-ingested.
- Remediation: attach a Render persistent disk, set persistent storage under `/var/data`, and make readiness treat ephemeral storage as degraded in production.

**H-3 (HIGH, confirmed) — OTP authentication/registration unavailable in production.**
- File: `backend/api/v1/auth.py:77-87`.
- Evidence: production returns 503; no email provider is integrated.
- Impact: OTP login and public registration are unusable.
- Remediation: integrate a production email provider and remove the guard, or explicitly drop OTP from the production product.

---

## 20. Medium-priority improvements

| ID | Finding | Location | Evidence / impact | Remediation |
| :--- | :--- | :--- | :--- | :--- |
| M-1 | Per-process rate limiting | `backend/core/rate_limit.py:1-80` | Limits multiply by worker/replica count; single worker today | Shared limiter (Redis/gateway) before scale-out |
| M-2 | In-memory OTP registry/limits | `backend/api/v1/auth.py:54-63` | Multi-instance OTP verify fails; unbounded dicts | DB/Redis with TTL and per-IP limits |
| M-3 | No refresh-token rotation | `backend/api/v1/auth.py:336-342` | 7-day replay window for a stolen refresh token | Rotate on use and revoke the previous `jti` |
| M-4 | Access token in localStorage, no CSP/HSTS | `AuthContext.tsx:24`, `api.ts:66`, `nginx.conf:30-35` | XSS could exfiltrate the token | Add a strict CSP/HSTS; consider memory storage + refresh cookie |
| M-5 | Unlinked documents are unowned | `documents.py:81`, `documents/service.py:231-233` | Any authenticated user with the UUID can read/delete | Require a patient or record an explicit owner |
| M-6 | `require_role` receives a list | `auth.py:520`, `deps.py:66` | `hospital_admin` is denied audit logs | Use `require_roles` |
| M-7 | `hospital_admin` can provision `admin` users | `auth.py:416-433`, `schemas/auth.py:9-30`, `deps.py:73-78` | Role-model ambiguity / privilege expansion | Restrict creatable roles or define the hierarchy explicitly |
| M-8 | Injection detection covers only the user query | `rag/service.py:58-59`, `rag/safety.py:101-114` | Uploaded document instructions reach the prompt with only prompt-level defense | Scan/sanitize retrieved content and validate output behavior |
| M-9 | No executor/heartbeat drain on shutdown | `main.py:63-64`, `jobs/service.py:28` | Deploys interrupt in-flight jobs | Drain with a timeout in the lifespan shutdown |
| M-10 | Weak Compose defaults | `deployment/docker-compose.prod.yml:8,56` | Default DB password / Qdrant key if env omitted | Require the variables (`${VAR:?}`) |
| M-11 | No backup/restore automation | repo-wide | Data-loss risk depends on managed services | Automate Neon PITR, Qdrant snapshots, storage backups and restore drills |
| M-12 | Vulnerable dev dependencies | `frontend/package-lock.json` | `npm audit`: 3 critical, 1 high, 4 moderate (dev only) | `npm audit fix`; plan Vite 8 |
| M-13 | Qdrant URL scheme not enforced HTTPS | `backend/core/config.py:136-137` | API key could be sent in cleartext | Reject non-HTTPS remote Qdrant in production |
| M-14 | Evaluation runs lack ownership | `backend/evaluation/service.py:71-79` | Any user can read benchmark runs | Filter by creator |
| M-15 | No Tesseract on Render native runtime | `render.yaml:18`, `backend/ingestion/ocr.py:169-184` | Scanned PDFs yield no text on Render | Deploy the Docker image or install OCR |
| M-16 | Automatic migrations on deploy | `render.yaml:23`, `backend.Dockerfile` | Multi-instance upgrade races | Run migrations as a separate pre-deploy step with a lock |
| M-17 | No statement/connection timeout | `backend/core/database.py:46-51` | Hung query holds a pool slot | Set `options=-c statement_timeout=...` or `connect_args` timeouts |

---

## 21. Unverified items

1. **Alembic metadata parity (`alembic check`)** - the read-only phase prohibits executing migrations, and the local DB is behind head (PG-1). The revision graph itself is verified.
2. **Vercel project settings** (root directory, environment variables, actual deployment) - require dashboard access.
3. **Render plan limits, disk attachment, memory/timeout behavior, and actual environment variables** - require dashboard access. The repository blueprint was reviewed.
4. **Neon connection string/SSL mode, pooling mode, and backup/PITR settings** - require credentials. No production DB was contacted.
5. **Qdrant Cloud cluster configuration and TLS certificate** - require credentials.
6. **Gemini live behavior, quotas, and error handling** - no paid call was permitted.
7. **OTP email delivery** - no provider exists.
8. **Backup/restore** - no automation in the repo; managed-service capabilities cannot be checked.
9. **Multi-process/multi-replica concurrency** - the DB-level guarantees are reviewed, but no multi-process load test was run (the task forbids production-like load).
10. **Browser-level XSS/CSP behavior** - static review only; no browser exploitation attempt.

---

## 22. Recommended remediation sequence

1. **Fix research authorization (H-1)** - enforce patient access on every research route/service method, filter listings, add cross-patient tests. (Highest security priority.)
2. **Fix production storage (H-2)** - attach a Render persistent disk, switch to persistent storage under `/var/data`, and fail/degrade readiness on ephemeral storage in production.
3. **Resolve OTP delivery (H-3)** - integrate an email provider or remove OTP from the production surface.
4. **Fix the authorization defects** - `require_role` list bug (M-6), `hospital_admin` role-creation policy (M-7), unlinked documents (M-5).
5. **Harden the token/session story** - refresh rotation (M-3), CSP/HSTS (M-4), OTP shared state (M-2).
6. **Harden deployment config** - require Compose secrets (M-10), enforce HTTPS for Qdrant/Postgres (M-13), separate the migration step (M-16), add timeouts (M-17), deploy OCR-capable runtime (M-15).
7. **Scale-out readiness** - shared rate limiter (M-1), executor drain (M-9), distributed job queue before multiple replicas.
8. **Operational readiness** - backups/restore drills (M-11), alerting on dead-letter/storage/health failures.
9. **Dependency and prompt-injection hygiene** - `npm audit fix` (M-12), document-content injection defenses (M-8).
10. **Complete the deferred migration parity check** on an isolated synthetic database in a phase that permits executing migrations.

---

## 23. Explicit deployment recommendation

**Do not deploy to production yet.**

The application code is close, but three high-severity blockers are confirmed: cross-patient research data exposure (application code), ephemeral document storage on Render (deployment configuration), and unusable OTP flows in production (missing external provider). In addition, backup/restore and the external cloud configurations are unverified.

Recommended path: fix H-1 and the authorization defects, correct the Render storage configuration, decide the OTP/email strategy, then run a staging deployment with real external services and a restore drill. Staging readiness is plausible after step 1-3; production readiness additionally needs backups, shared rate limiting, and a distributed job strategy if more than one instance will run.

---

## 24. Git safety confirmation

- Branch remains `main`; HEAD remains `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`.
- Zero staged files; no commit was created; nothing was pushed; nothing was deployed.
- All 27 pre-existing modified tracked files remain modified and unchanged in content by this audit.
- All pre-existing untracked reports and code files remain.
- The only file created by this audit is `PHASE_9B_INDEPENDENT_PRODUCTION_AUDIT_REPORT.md`.

Final `git status --short` was captured immediately after writing this report and is summarized above (same working tree as the baseline, plus this untracked report).

---

## Final verdict

**NOT READY**

One or more high-severity security or reliability blockers remain (H-1 research authorization bypass, H-2 ephemeral document storage on Render, H-3 unavailable OTP in production), and several important external areas are unverified. The core authentication, patient-scoped authorization, RAG revalidation, shared-binary reclamation, and job-leasing implementations are independently verified as sound for a single-instance deployment.

---

## Phase 9C status update

- **H-3 (OTP authentication unavailable in production): NOT APPLICABLE TO DEMO PRODUCT - OTP REMOVED FROM INTENDED DEMO AUTHENTICATION FLOW.** The demonstration product authenticates through the five fixed demo personas only; no email provider will be built. The legacy OTP endpoints remain disabled in production.

