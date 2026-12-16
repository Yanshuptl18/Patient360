# Patient360 Phase 9E.1 — Targeted Vector Isolation and Deployment Security Remediation

**Date:** 2026-12-16
**Project:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged)
**Primary input report:** `PHASE_9E_FINAL_ZERO_COST_DEPLOYMENT_AUDIT_REPORT.md`
**Mode:** Targeted remediation. No commit, push, deploy, external service change, destructive database/vector operation, or real patient data.

---

## 1. Executive summary

Phase 9E.1 remediates the independently confirmed Phase 9E findings. The HIGH-severity cross-patient vector-search exposure (F-01) is fixed at every layer: the request schema now requires `patient_id`, the route always authorizes it against the caller's real patient permissions before touching Qdrant, and the vector store itself rejects an empty scope and always applies a patient payload filter. The original exploit is no longer reproducible: a filtered search still returns `patient-A` only, while an unfiltered search now raises `ValueError("patient_id is required for vector search")` instead of returning `patient-A` and `patient-B`.

The remaining targeted items are also addressed:

- **F-02:** `frontend/vercel.json` now defines CSP, frame denial, `nosniff`, referrer policy, permissions policy and HSTS for the Vercel frontend target. Configuration is tested; deployed headers are not verified (no deployment authorized).
- **F-03:** five additional curated synthetic PDFs were added, so all ten seeded demo documents now have a matching restorable binary and a content-addressed hash.
- **F-04:** the production Compose file no longer ships usable default credentials; it fails clearly when `POSTGRES_PASSWORD`, `QDRANT_API_KEY`, `SECRET_KEY` or `GEMINI_API_KEY` is missing.
- **`user=None` document read authorization** now fails closed.

Final verification: Ruff clean, MyPy clean (102 files), full backend suite **344 tests / 340 passed / 4 skipped / 0 failed**, 15 new Phase 9E.1 tests passing, frontend type-check clean, 24 Vitest tests passing, production build successful, Compose configuration validated with and without required secrets, Alembic single head unchanged.

**Verdict: READY FOR FINAL INDEPENDENT AUDIT** (with the documented non-blocking limitations and the external/deployed-header verification noted below).

---

## 2. Initial Git baseline

Recorded before any change:

| Check | Result |
| :--- | :--- |
| Branch | `main` |
| HEAD | `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (matches expected) |
| Staged | None |
| Modified tracked files | 44 (all Phase 9A–9D work preserved) |
| Untracked files | 34 (all prior reports, new modules, demo assets and tests preserved) |
| Unexpected commits | None |

No `git reset`, `clean`, `stash` or checkout was used at any point.

---

## 3. F-01 root cause and fix

### Root cause

The dense vector search endpoint treated the patient scope as optional at three independent layers:

1. `VectorSearchRequest.patient_id` was `str | None = None`.
2. The route only checked authorization inside `if request.patient_id:`.
3. `QdrantVectorStore.search` only built a payload filter when `patient_id` was truthy; otherwise it queried the entire collection.

Any one of those layers would have been sufficient to leak across patients, and no test exercised the omitted-id path.

### Changes

| File | Change |
| :--- | :--- |
| `backend/schemas/vector.py` | `patient_id: str = Field(..., min_length=1, ...)` — required, non-empty. Missing, `null` or `""` now yields HTTP 422. |
| `backend/api/v1/vector.py` | Authorization is unconditional: `check_user_patient_access(db, user=current_user, patient_id=request.patient_id, min_permission="read")` runs before `get_vector_store()`; failure raises 403. The comment explicitly states there is no unfiltered mode. |
| `backend/vector/store.py` | `search(..., patient_id: str, ...)` now rejects empty/blank scope with `ValueError` and **always** constructs the Qdrant `Filter(must=[FieldCondition(key="patient_id", ...)])`. No `None` filter path remains. |
| `frontend/src/services/api.ts` | `vectorSearch` payload now types `patient_id` as required. `SemanticSearchModal` already receives a required `patientId` prop, so no UI behavior changes. |

No unrestricted administrative mode was added. Administrators must still name a patient, and they are authorized through the existing `check_user_patient_access` utility (which is platform-wide for `admin`/`hospital_admin` by design).

### Exploit reproduction (before and after)

Isolated in-memory Qdrant with two synthetic chunks (`patient-A`, `patient-B`) and a deterministic fake 384-dim embedder:

```text
BEFORE FIX - filtered:   ['patient-A']
BEFORE FIX - unfiltered: ['patient-A', 'patient-B']

AFTER FIX  - filtered:   ['patient-A']
AFTER FIX  - unfiltered: rejected -> patient_id is required for vector search
```

---

## 4. Vector authorization design

Request flow after the fix:

```text
Frontend (patientId required)
  -> POST /api/v1/vector/search  { query, patient_id }
  -> Pydantic VectorSearchRequest: patient_id required, min length 1     [422 if absent/null/empty]
  -> get_current_user (JWT signature, expiry, type, jti/sid revocation)
  -> check_user_patient_access(..., min_permission="read")                 [403 if not authorized]
  -> get_vector_store().search(query, patient_id)
  -> Qdrant Filter(must=[patient_id == <authorized id>])                   [always]
```

Fail-closed properties:

- Missing/invalid JWT → 401 by the existing dependency.
- Missing/`null`/empty `patient_id` → 422 before any store access.
- Unauthorized patient (including a tampered or foreign id) → 403 before any store access.
- Empty authorization context (`user=None` in document reads) → `AuthorizationError`.
- Direct service call with no patient scope → `ValueError` before embedding or Qdrant.
- No code path constructs an unfiltered `query_filter`.

All legitimate callers already supplied a patient id (`backend/retrieval/service.py`, agent tools, RAG); the only optional caller was the API schema, which is now required.

---

## 5. Regression tests and exploit reproduction

New file: `tests/integration/test_phase9e1_remediation.py` (15 tests, all passing).

| Requested scenario | Test |
| :--- | :--- |
| 1. Patient A searches A: allowed | `test_patient_can_only_search_authorized_vectors` (200, all results `patient_id == A`) |
| 2. Patient A searches B: denied | `test_patient_cannot_search_another_patient` (403) |
| 3. Patient A omits `patient_id`: rejected | `test_missing_null_or_empty_patient_id_is_rejected[...]` (422, admin token) |
| 4. Patient A sends `null`: rejected | Same parametrized test (422) |
| 5. Patient manipulates the id | `test_tampered_patient_id_is_denied` (403) |
| 6. Patient persona vs another patient | `test_patient_cannot_search_another_patient` |
| 7. Doctor unauthorized patient | `test_doctor_and_nurse_without_grant_are_denied` (403) |
| 8. Nurse unauthorized patient | Same test (403) |
| 9. Hospital Administrator intended scope | `test_hospital_admin_is_still_scoped_to_the_requested_patient` (200, results only for requested patient) |
| 10. System Administrator cannot trigger unrestricted search | Parametrized missing/null/empty test using `admin_headers` (422) |
| 11. No Qdrant search after failed authorization | `test_no_qdrant_search_runs_after_failed_authorization` (spy records zero calls on 403) |
| 12. Direct service call cannot search unfiltered | `test_direct_service_invocation_cannot_search_unfiltered` (`None`, `""`, `"   "` all raise `ValueError`) |

The test DB is the existing session-scoped isolated SQLite database; vectors use the embedded in-memory Qdrant instance. Unique synthetic MRNs isolate each test from suite ordering.

---

## 6. F-02 security header changes

`frontend/vercel.json` now has a `headers` block applied to `/(.*)`:

| Header | Value |
| :--- | :--- |
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' https://patient360-backend.onrender.com; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'` |
| `X-Frame-Options` | `DENY` |
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` |

CSP justification: the SPA loads only same-origin Vite assets; it uses React inline **style attributes** (hence `style-src 'unsafe-inline'`, no `unsafe-inline`/`unsafe-eval` for scripts); it connects either same-origin via the `/api` rewrites or directly to the documented Render origin (both allowed in `connect-src`); images may be `data:`/`blob:`; no frames, objects, or external forms are used. HSTS is appropriate because Vercel serves production over HTTPS.

Verified locally: JSON parses and `test_vercel_config_sets_security_headers` asserts each required header. **Deployed response headers are NOT verified** (no deployment authorized).

---

## 7. F-03 document restoration changes

Five curated synthetic PDFs were added under `demo_data/documents/` and registered in `DEMO_DOCUMENTS`:

| File | Document title | Patient | Type |
| :--- | :--- | :--- | :--- |
| `marcus_oncology_followup.pdf` | Thoracic Oncology Clinical Follow-Up Note | SYNTH-10002 | patient_record |
| `arthur_intake_2021.pdf` | Hospital Admission Intake Record (2021) | SYNTH-10004 | patient_record |
| `arthur_ed_anaphylaxis_2023.pdf` | Emergency Department Encounter Note (2023) | SYNTH-10004 | discharge_summary |
| `emperor_reduced_nejm_2020.pdf` | EMPEROR-Reduced: Cardiovascular Outcomes with Empagliflozin in Heart Failure | (research library) | research_paper |
| `dapa_ckd_nejm_2020.pdf` | DAPA-CKD: Dapagliflozin in Patients with Chronic Kidney Disease | (research library) | research_paper |

There are now **10 curated entries for 10 seeded documents**. The seeder already prefers curated bytes by exact title, so no seeder logic change was needed; each seeded document now gets `file_path = {sha[:2]}/{sha}.pdf` and a matching `file_hash_sha256`.

Verification:

- `test_every_seeded_demo_document_has_a_curated_pdf` parses the seeder's `docs_spec` block and asserts its title set equals `DEMO_DOCUMENTS` exactly (this test caught and corrected an EMPEROR title mismatch during development).
- `test_every_curated_demo_pdf_is_valid_and_synthetic` opens each PDF with PyMuPDF, checks the `%PDF-` header, presence of synthetic-data labeling, and that the file hash equals `curated_pdf_sha256`.
- Existing `test_phase9d_zero_cost_deployment.py` restoration tests still pass: idempotent restore, never overwrite, never delete, hash mismatch and legacy path skipped, missing metadata not invented, no duplicates.
- Restoration mechanics use the same non-destructive code path (unchanged); the real Render restart remains externally unverified.

Status: **FIXED AND TESTED** (temporary-directory simulation; real Render restart not executed).

---

## 8. F-04 Docker configuration changes

`deployment/docker-compose.prod.yml` now requires secrets instead of defaulting to usable values:

| Variable | Before | After |
| :--- | :--- | :--- |
| `POSTGRES_PASSWORD` | `patient360_production_password` | `${POSTGRES_PASSWORD:?POSTGRES_PASSWORD must be set}` |
| `DATABASE_URL` | built with the default password | built with the required variable |
| `QDRANT_API_KEY` | `change_me_qdrant_api_key` | `${QDRANT_API_KEY:?QDRANT_API_KEY must be set}` |
| `SECRET_KEY` | `${SECRET_KEY}` (empty if unset) | `${SECRET_KEY:?SECRET_KEY must be set}` |
| `GEMINI_API_KEY` | `${GEMINI_API_KEY}` (empty if unset) | `${GEMINI_API_KEY:?GEMINI_API_KEY must be set}` |

Validation (no containers started, stopped or recreated):

- With dummy non-secret values supplied: `docker compose -f deployment/docker-compose.prod.yml config` → exit 0 (rendered output suppressed; no secret printed).
- Without the variables: exit 1 with clear messages, e.g. `required variable POSTGRES_PASSWORD is missing a value: POSTGRES_PASSWORD must be set`.
- The local development `deployment/docker-compose.yml` was not changed.

Status: **FIXED AND TESTED**.

---

## 9. Low-severity review

| Item | Decision | Evidence / recommendation |
| :--- | :--- | :--- |
| `user=None` in document read authorization | **FIXED AND TESTED** | `backend/documents/service.py` now raises `AuthorizationError` when a patient-linked document is read without a user. Test: `test_document_read_without_user_fails_closed`. All existing callers pass a user, so behavior is unchanged in practice. |
| `hospital_admin` admin-equivalent permissions | **NOT FIXED** (documented) | `ADMIN_ROLES` admits `hospital_admin` to `require_role("admin")` routes (user listing, non-admin provisioning) and patient-wide access. This is the documented single-tenant design (Phase 9B), not a new escalation; admin/hospital-admin creation is blocked. Recommendation: explicit per-route permission matrix. |
| Shared per-process rate limiting | **NOT FIXED** (documented) | `SlidingWindowRateLimiter` is in-memory per process. On Render, with `TRUSTED_PROXY_IPS` empty, all clients share one bucket. One worker is sufficient today; multiple replicas need a shared limiter. |
| In-process job executor shutdown | **NOT FIXED** (documented) | `ThreadPoolExecutor` is not drained at shutdown; lease-aware recovery makes interrupted jobs retryable. Recommendation: drain/cancel on shutdown or move to a durable queue. |
| Evaluation benchmark access | **NOT FIXED** (documented) | The 50-item benchmark is a deterministic simulation over frozen `mock_context`, callable by any authenticated user; it does not read patient data. Recommendation: label as simulated and/or restrict to admins. |
| LocalStorage token / no refresh rotation | **NOT FIXED** (documented) | Access token in `localStorage`; refresh returns the same token. Mitigated by short expiry and server-side revocation. Recommendation: httpOnly cookie or rotation with reuse detection. |
| Development-only npm vulnerabilities | **NOT FIXED** (no upgrade in this phase) | `npm audit --omit=dev` → 0 vulnerabilities; full audit → 8 dev-toolchain issues (4 moderate, 1 high, 3 critical). Upgrade dev tooling separately. |

No large architectural rewrite was performed.

---

## 10. Test results

| Check | Exact command | Exit | Result |
| :--- | :--- | :--- | :--- |
| Ruff | `.\.venv\Scripts\python.exe -m ruff check .` | 0 | All checks passed |
| MyPy | `.\.venv\Scripts\python.exe -m mypy backend` | 0 | No issues in 102 source files |
| Full backend suite | `.\.venv\Scripts\python.exe -m pytest tests -q` | 0 | **344 tests, 340 passed, 4 skipped, 0 failed** (JUnit XML) |
| New Phase 9E.1 tests | `pytest tests/integration/test_phase9e1_remediation.py -q` | 0 | **15 tests, 15 passed, 0 skipped** |
| Frontend type-check | `npm run type-check` | 0 | 0 errors |
| Frontend tests | `npm test` | 0 | 8 files, 24 tests passed |
| Frontend build | `npm run build` | 0 | Success (JS 402.12 kB / gzip 92.44 kB; CSS 37.69 kB / gzip 6.95 kB) |
| Alembic heads | `.\.venv\Scripts\python.exe -m alembic heads` | 0 | `3f7a9c1d2e40 (head)` — single head |
| Alembic history | `.\.venv\Scripts\python.exe -m alembic history` | 0 | 5 linear revisions, unchanged |
| Compose config (with required values) | `docker compose -f deployment/docker-compose.prod.yml config` | 0 | Valid |
| Compose config (missing values) | Same, variables unset | 1 | Clear "must be set" errors |
| Vercel config | `ConvertFrom-Json frontend/vercel.json` | 0 | Valid JSON |

The 4 skips are the pre-existing live-gated tests (`RUN_LIVE_INFRA_TESTS=1`): `test_phase2_live_infra.py:71`, `test_phase2_live_infra.py:129`, `test_phase3_live_services.py:45`, `test_phase9a2_storage_integrity.py:581`. They are reported as skipped, never as passed.

No migration was added or run against any existing database. Alembic head and history are unchanged.

---

## 11. Remaining risks

1. **Deployed-layer verification.** Vercel headers, Render readiness, real restart behavior, live Qdrant collection configuration and live PostgreSQL parity are unverified without accounts/credentials; they are configuration-complete locally.
2. **Free-tier durability.** Render spins down after 15 minutes idle and loses `/tmp`; Qdrant Free clusters suspend after a week of inactivity and can be deleted after four. Demo binaries and vectors are reconstructible; user uploads are not (disclosed in the UI).
3. **Public demo identities.** `DEMO_ACCOUNTS_ENABLED=true` lets anyone select any persona, including administrators. This is intentional for synthetic data only and must be disabled outside the demo.
4. **Single-instance assumptions.** Per-process rate limiting, in-memory BM25 and the in-process job executor require one Render worker (as configured).
5. **Prompt-injection mitigation is heuristic.** Delimiters plus instruction filtering reduce but do not eliminate injection risk.
6. **Backups are documented, not automated.** Neon Free provides a short restore window and one manual snapshot; PDFs are in Git; vectors are rebuildable.
7. **Dev-only npm vulnerabilities** remain in the test/build toolchain.
8. **Curated PDFs are short synthetic placeholders**, not full clinical documents; chunk text is richer than the PDF body.

---

## 12. Git safety confirmation

- Branch remains `main`; HEAD remains `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`.
- Nothing was staged, committed, pushed or deployed.
- No prior modification or report was discarded or overwritten.
- Files modified in Phase 9E.1: `backend/schemas/vector.py`, `backend/api/v1/vector.py`, `backend/vector/store.py`, `backend/documents/service.py`, `frontend/src/services/api.ts`, `frontend/vercel.json`, `backend/demo/restore.py` (within the untracked `backend/demo/`), `deployment/docker-compose.prod.yml`.
- Files created in Phase 9E.1: `demo_data/documents/marcus_oncology_followup.pdf`, `arthur_intake_2021.pdf`, `arthur_ed_anaphylaxis_2023.pdf`, `emperor_reduced_nejm_2020.pdf`, `dapa_ckd_nejm_2020.pdf`, `tests/integration/test_phase9e1_remediation.py`, and this report.
- Working-tree counts after this phase: 48 modified tracked files and 35 untracked entries before this report (36 including it) — the pre-existing 44 modified / 34 untracked baseline plus exactly the Phase 9E.1 changes.

Final `git status --short` is shown in the session after this report is written.

---

## 13. Explicit deployment recommendation

**READY FOR FINAL INDEPENDENT AUDIT.**

F-01 is fixed at schema, route and service layers and covered by 15 regression tests, including the previously missing omitted-scope path. F-02–F-04 and the `user=None` fail-closed issue are remediated and locally verified. The full backend and frontend gates pass.

Final staging is still subject to independent re-audit and external verification: deployed Vercel headers, Render restart behavior, live Qdrant/PostgreSQL configuration, free-tier quotas, and the documented single-instance/free-tier limitations. The public demo must remain synthetic-data only, and `DEMO_ACCOUNTS_ENABLED` must be false outside it.
