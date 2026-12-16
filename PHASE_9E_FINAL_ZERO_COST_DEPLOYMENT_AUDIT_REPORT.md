# Patient360 Phase 9E — Final Independent Zero-Cost Deployment Preflight Audit

**Date:** 2026-12-16
**Project:** `E:\project\Patient360`
**Repository:** `https://github.com/Yanshuptl18/Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged)
**Auditor role:** independent application security / DevSecOps / AI platform / production-readiness review
**Mode:** AUDIT ONLY. No source, test, configuration or `.env` change; no commit, push, deploy, external account change, Docker operation, paid API call, or real patient data.

---

## 1. Executive summary

Patient360's Phase 9A–9D hardening is real and largely holds up under independent inspection: demo authentication is fixed-identity and server-mapped, JWT revocation is durable, research endpoints are patient-scoped, document ownership has explicit patient/research/system scopes, content-addressed storage is atomic and reference-aware, the ephemeral-storage story is honest, and the zero-cost architecture contains no mandatory paid dependency.

However, this audit found **one HIGH-severity cross-patient data exposure that the earlier audits missed**:

- `POST /api/v1/vector/search` accepts an **optional** `patient_id`. When it is omitted, the route performs no authorization check and calls Qdrant with **no payload filter**, returning chunks from **every patient** to any authenticated user (including the patient persona). This was reproduced in isolation: an unfiltered in-memory Qdrant search returned chunks for both `patient-A` and `patient-B`. The existing isolation test only exercises requests that *supply* `patient_id`.

A second, non-blocking gap is that the **Vercel Hobby** frontend target has no security headers (the CSP/HSTS/frame headers live only in the nginx configuration used by the Docker topology). Further limitations: only 5 of the 10 seeded demo documents are curated/restorable after an ephemeral restart, the production Compose file still has weak default credentials, and the in-process job executor and rate limiter remain single-instance designs.

Verification executed in this phase: Ruff clean, MyPy clean (102 files), backend suite **exit 0 with 329 results, 4 skipped** (live-gated), a targeted 56-test security/RAG/agent/demo subset with **0 failures and 0 skips**, frontend type-check/tests/build clean, single Alembic head with metadata parity on a fresh isolated SQLite database, and an independent PDF-restoration simulation (idempotent, non-overwriting, non-inventing).

**Verdict: NOT READY** (one HIGH-severity isolation defect). It is a small, well-bounded fix; the rest of the architecture is compatible with the zero-cost target subject to the documented limitations.

---

## 2. Audit scope

| Area | What was inspected |
| :--- | :--- |
| Demo auth | `backend/api/v1/auth.py`, `backend/auth/service.py`, `backend/core/security.py`, `backend/api/deps.py`, `frontend/.../DemoRoleSelector.tsx`, `LoginModal.tsx`, `AuthContext.tsx`, `api.ts` |
| Patient/research isolation | `backend/research/service.py`, `backend/api/v1/research.py`, `backend/patients/service.py`, `backend/documents/service.py`, `backend/api/v1/vector.py`, `backend/api/v1/rag.py`, `backend/retrieval/service.py` |
| Storage | `backend/documents/storage.py`, `backend/documents/service.py`, `backend/api/v1/documents.py`, `backend/api/v1/health.py` |
| Demo restoration | `backend/demo/restore.py`, `scripts/seed_demo_data.py`, `demo_data/documents/`, `.gitignore` |
| Vectors | `backend/vector/store.py`, `backend/retrieval/bm25.py`, `backend/rag/*` |
| Agents | `backend/agents/graph.py`, `tools.py`, `service.py`, `backend/api/v1/agents.py` |
| Deployment | `render.yaml`, `frontend/vercel.json`, `deployment/docker/*.Dockerfile`, `deployment/nginx/*`, `deployment/docker-compose*.yml`, `backend/core/config.py`, `.env.example`, `PRODUCTION_ENVIRONMENT_VARIABLES.md`, `DEPLOYMENT.md`, `ARCHITECTURE.md` |
| Operations | `backend/jobs/service.py`, `backend/models/job.py`, `backend/core/rate_limit.py`, `backend/auth/revocation.py`, `alembic/` |
| Prior reports | Phase 9A, 9A.1, 9A.2, 9A.3, 9B, 9C, 9D (read as historical evidence, not proof) |

Out of scope by instruction: external provider accounts and clusters, Docker start/stop, live paid LLM calls, real patient data, repository mutation.

---

## 3. Safety confirmation

- No application source, test, configuration, migration or `.env` file was modified.
- No `git reset`, `clean`, `stash`, checkout, staging, commit, push or deploy was performed.
- No Render, Vercel, Neon or Qdrant account/cluster was touched.
- No Docker container was started, stopped, restarted or recreated.
- No migration was run against an existing or external database. A migration chain was applied only to a **fresh, isolated SQLite file in the system temp directory** to verify metadata parity.
- No existing PDF, database, backup or volume was deleted. All simulations used temporary directories outside the repository.
- No secret value was printed. Only file names and non-secret placeholders appear.
- No paid Gemini call was made; live-gated tests remained skipped.
- The only file created in the repository is this report.

---

## 4. Git baseline

| Check | Result |
| :--- | :--- |
| Working directory | `E:\project\Patient360` |
| Branch | `main` |
| HEAD | `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` |
| Expected HEAD | `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` — **matches** |
| Staged changes | None (`git diff --cached --stat` empty) |
| Modified tracked files | 43 |
| Untracked files | 32 before this report (33 including this report) |
| Unexpected commits | None. Recent history: `1018b8c`, `1d8ecc0`, `e30914b`, `8df54ce`, `133d0af` |
| Prior Phase 9A–9D work | Preserved (modified files and all prior reports remain untracked/uncommitted exactly as delivered) |

The full working tree had the same 43 modified / 32 untracked entries before and after all verification commands; the test runs created no tracked or untracked repository artifacts.

---

## 5. Phase 9A–9D claim verification

Prior verdicts are historical evidence only. Each is compared with what this audit independently observed.

| Phase | Reported verdict | Independent observation | Status |
| :--- | :--- | :--- | :--- |
| 9A | READY FOR NEXT PHASE | Hardening is present: durable revocation, shared rate-limiter module, atomic job claim/lease, atomic storage writes. | Consistent |
| 9A.1 | BLOCKED (cross-document binary deletion) | The defect was real; the current `delete_binary_if_unreferenced` + advisory lock implementation addresses it. | Consistent (fixed later) |
| 9A.2 | Fix verified | `upload_document` reconciles binaries on failed metadata commit; deletion re-checks active references under a lock. | Consistent |
| 9A.3 | Fix verified | Lease-aware recovery, heartbeat, atomic retry, write-level job permission, research isolation and audit-role fixes all present in source. | Consistent |
| 9B | NOT READY | Many findings were fixed in 9C. However 9B graded `/vector/search` **PASS** using only `patient_id`-supplied requests; this audit found the omitted-`patient_id` path leaks across patients (F-01). | Partially superseded; one missed finding |
| 9C | CONDITIONALLY READY | Research isolation, admin-creation restriction, document scopes and demo auth are implemented and tested. The vector-search gap above was not covered. | Conditional still applies |
| 9D | CONDITIONALLY READY | Curated PDFs restore idempotently without overwrite/invention (independently reproduced). Render blueprint has no disk and honest ephemeral readiness. | Consistent, with new gaps F-01/F-03 |

No report claim was accepted merely because the report stated it.

---

## 6. Five demo account verification

`DEMO_PERSONAS` (`backend/auth/service.py:62-108`) defines exactly five keys: `doctor`, `nurse`, `hospital_admin`, `patient`, `system_admin`. The frontend selector (`frontend/src/components/DemoRoleSelector.tsx:36-107`) renders exactly those five cards.

| Requirement | Evidence | Result |
| :--- | :--- | :--- |
| Exactly five predefined personas visible | `DemoRoleSelector.tsx:36-107` (5 entries); `/auth/demo-roles` derives its list from `DEMO_PERSONAS` | PASS |
| All five can log in | `tests/integration/test_auth.py::test_demo_login_all_five_roles` executed in this audit's 56-test subset (passed); `test_phase9c_remediation.py:121-123` loops all personas | PASS |
| Each maps to a fixed backend identity | `ensure_demo_user_and_permissions` looks up by fixed email and rewrites name/role to the canonical persona (`auth/service.py:158-189`) | PASS |
| Frontend cannot supply user id/role | `DemoLoginRequest` has only `role_key` (`schemas/auth.py:97-98`); extra body fields are ignored; `test_demo_login_cannot_escalate_role_from_request_body` passed | PASS |
| Unknown role key rejected | `auth/service.py:165-170` raises 400 `INVALID_DEMO_ROLE`; `test_demo_login_invalid_role` passed | PASS |
| Hospital admin cannot create/promote system admin | `auth.py:448-457` blocks `admin`/`hospital_admin` creation unless caller is `admin`; Phase 9C tests passed | PASS |
| Demo selector is not an unrestricted auth bypass | It *is* public persona selection by design (documented in `render.yaml:12-15`); it is rate-limited and only runs when `DEMO_ACCOUNTS_ENABLED`/`DEMO_MODE` is enabled. It is not a credential bypass for arbitrary accounts. | PASS WITH LIMITATIONS (public admin persona by design) |

Note: because the demo is public, any visitor may select the `system_admin` card. That is the documented intent of a synthetic-data public demo, not an escalation from the `hospital_admin` session.

---

## 7. Authentication and authorization audit

| Control | Evidence | Result |
| :--- | :--- | :--- |
| JWT signed normally, algorithm pinned | `jwt.encode/decode` with `algorithms=[settings.ALGORITHM]` (`core/security.py:48,72,81-85`) | PASS |
| Token types enforced | `decode_token(..., expected_type=...)` (`security.py:92-93`); refresh endpoint requests `refresh`, protected routes `access` | PASS |
| Expiration enforced | `exp` claim set; PyJWT rejects expired tokens (`security.py:45,69,86-87`) | PASS |
| `jti` and `sid` present | `security.py:43-44,67-68` | PASS |
| Revocation active | `get_current_user` calls `is_token_or_session_revoked` (`deps.py:45-47`); DB-backed rows (`auth/revocation.py`) | PASS |
| Logout revokes session | `auth.py:382-392` revokes access `jti`, `sid`, and matching refresh token | PASS |
| Expired session clears frontend | 401 dispatches `patient360:auth-expired`; `AuthContext` clears token/user (`api.ts:146-150`, `AuthContext.tsx:63-69`) | PASS |
| Refresh behavior | Refresh preserves `sid`, checks revocation (`auth.py:341-359`). Refresh-token rotation is **not** implemented (same refresh token returned). | PASS WITH LIMITATIONS |
| Password login for demo personas blocked | `auth.py:288-295` | PASS |
| Legacy OTP | Login UI is demo-only (`LoginModal.tsx:10-16,56`); OTP endpoints raise 503 in production (`auth.py:93-103`). Isolated legacy code cannot interfere with the demo flow. | PASS |
| Persona isolation — patient | `check_user_patient_access` requires an explicit grant for non-admin roles (`patients/service.py:62-92`); patient gets read access only to SYNTH-10001 (`seed_demo_data.py:199-202`, `auth/service.py:197-210`) | PASS |
| Persona isolation — nurse / doctor | Granted per-patient read/write; no admin role | PASS |
| Persona isolation — hospital admin | Platform-wide for patient operations (`patients/service.py:73,102,127`) and passes `require_role("admin")` (`deps.py:63,75-76`) | PASS WITH LIMITATIONS (F-06) |
| Admin provisioning restricted | `auth.py:448-457` | PASS |

### Finding F-06 (LOW) — `hospital_admin` is admin-equivalent on several routes

- **Severity:** LOW (role-model limitation, documented as by-design in Phase 9B).
- **Files:** `backend/api/deps.py:62-101`, `backend/api/v1/auth.py:431-468`, `backend/api/v1/patients.py:122-139`.
- **Evidence:** `ADMIN_ROLES = {"admin", "hospital_admin"}`; `require_role("admin")` and `require_roles(["admin"])` both admit `hospital_admin`. Consequently a hospital administrator can list all users, provision non-admin users, and (when `DEMO_ACCOUNTS_ENABLED` is false) delete a patient dossier.
- **Impact:** broader authority than the "Hospital Administrator" label implies; not an escalation to the `admin` role itself (creation of admin/hospital admin accounts is blocked).
- **Remediation:** define an explicit permission matrix per route or require `admin` strictly for system-destructive operations.
- **Status:** Confirmed.

---

## 8. Patient isolation audit

### Finding F-01 (HIGH, CONFIRMED) — unauthenticated-in-scope cross-patient dense vector search

- **Severity:** HIGH.
- **Files:**
  - `backend/schemas/vector.py:10` — `patient_id: str | None = Field(default=None, ...)`
  - `backend/api/v1/vector.py:42-65` — authorization check only `if request.patient_id:`; then `store.search(..., patient_id=request.patient_id)`
  - `backend/vector/store.py:226-243` — filter is constructed only `if patient_id`; otherwise `query_filter=None` (whole collection)
- **Evidence / reproduction (isolated, synthetic, in-memory Qdrant):**
  - Upserted two synthetic chunks (`patient-A`, `patient-B`) with a deterministic fake 384-dim embedder.
  - `store.search("synthetic", patient_id="patient-A")` → `['patient-A']` (filter works).
  - `store.search("synthetic", patient_id=None)` → `['patient-A', 'patient-B']` (no filter).
  - The route requires only `get_current_user`, so any persona (including `patient`) can call `POST /api/v1/vector/search` with `{"query": "...", "top_k": 50}` and receive other patients' chunk content, titles, document ids and patient ids.
- **Why earlier audits missed it:** `tests/integration/test_vector_indexing.py:109-172` only tests requests that include `patient_id` (unauthorized patient id → 403; wrong patient id → empty). No test omits it. Phase 9B marked the route PASS on that basis.
- **Impact:** breaks the central patient-isolation guarantee; exposes cross-dossier clinical text and metadata to any authenticated user. It also exposes research-library chunks (`patient_id = null`) and every patient's chunks in one call.
- **Recommended remediation:** make `patient_id` required for this endpoint (as `HybridSearchRequest` already does), or restrict unfiltered search to `admin`/`hospital_admin`, or pass the caller's authorized patient-id set into the Qdrant filter. Add a regression test: a patient-persona request without `patient_id` must be rejected or return only that patient's chunks.
- **Status:** Confirmed (reproduced).

Other isolation checks:

| Attempt | Evidence | Result |
| :--- | :--- | :--- |
| Cross-patient study listing | `_authorized_study_query` filters by authorized patient ids plus shared research papers (`research/service.py:33-57`) | PASS |
| Direct study id access | `get_study` uses the authorized query; generic 404 (`research/service.py:163-174`) | PASS |
| Mixed-authority comparison | Rejects the whole request if any id is unauthorized (`research/service.py:188-196`) | PASS |
| Unauthorized export | Export delegates to `compare_studies` (`research/service.py:214-228`) | PASS |
| Cross-patient document extraction | `get_document` enforces read scope (`research/service.py:73`) | PASS |
| Document id manipulation | Same path; soft-deleted rows excluded (`documents/service.py:286-294`) | PASS |
| Unlinked document access | Non-research, non-patient docs require privileged role (`documents/service.py:52-69`) | PASS |
| Research library access | Authenticated read-only; writes privileged (`documents/service.py:47-86`) | PASS |
| System document access | Privileged only | PASS |
| RAG cross-patient evidence | Route checks patient access first (`rag.py:44-50`); retrieval is patient-filtered and SQL-revalidated (`retrieval/service.py:72-126,152-156`) | PASS |
| Hybrid search without patient | Schema requires `patient_id` (`schemas/vector.py:42-48`); route authorizes (`vector.py:96-99`) | PASS |

---

## 9. Document ownership audit

| Requirement | Evidence | Result |
| :--- | :--- | :--- |
| Patient-linked documents scoped | `ensure_document_read/write_access` use `check_user_patient_access` (`documents/service.py:52-86`) | PASS |
| Research library read-only | `is_shared_library_document` → read for any authenticated user; write only privileged (`service.py:47-49,83-86`) | PASS |
| System documents admin-only | Non-patient, non-research docs require privileged role (`service.py:63-69,83-86`) | PASS |
| Unlinked documents not global | Same scope model; creation without patient rejected for non-privileged users (`service.py:207-212`) | PASS |
| Upload/deletion enforce authorization | Upload requires patient write access or privileged role; delete requires write scope (`service.py:203-212,316-325`) | PASS |
| Research extraction enforces doc auth | `research/service.py:73` | PASS |
| Upload with no patient association | API requires `patient_id` (`documents.py:94-99`) | PASS |

Storage behavior:

| Requirement | Evidence | Result |
| :--- | :--- | :--- |
| Backend can write | `DocumentStorage` creates base dir and writes atomically (`storage.py:31-71`); readiness probe writes/removes a probe file (`health.py:107-109`) | PASS |
| Explicit non-durable identification | `health.py:112-129` message says "writable but NOT durable"; `main.py:28-32` startup warning | PASS |
| No false persistence claim | `STORAGE_MODE=ephemeral` only returns UP when acknowledged; never called persistent; `render.yaml` has no `disk:` block | PASS |
| `EPHEMERAL_STORAGE_ACKNOWLEDGED` enforced | `health.py:116-129`; default false (`config.py:92`) | PASS |
| No mandatory paid storage | Ephemeral `/tmp` path validated for production (`config.py:181-187`) | PASS |
| Atomic writes | temp file + `fsync` + `os.replace` (`storage.py:47-66`) | PASS |
| Reference-aware deletion | advisory lock + active reference count (`documents/service.py:136-168`) | PASS |
| Shared PDF deletion cannot break another patient | Same reference-count logic; regression tests in `test_phase9a2_storage_integrity.py` passed | PASS |
| Controlled storage errors | `OSError` → 503 `STORAGE_UNAVAILABLE` (`documents/service.py:230-239`, `documents.py:185-198`) | PASS |

Upload behavior:

| Requirement | Evidence | Result |
| :--- | :--- | :--- |
| Streamed size enforcement | Chunked read, rejects as soon as the limit is exceeded (`documents.py:59-73,101-107`) | PASS WITH LIMITATIONS (Starlette has already spooled the body; enforcement is at handler read time) |
| PDF validation | Magic bytes + parser validation (`documents/validator.py`, called at `service.py:194`) | PASS |
| Filename sanitization | Storage path is content-addressed; download header strips quotes/slashes/CR/LF (`documents.py:44-56`) | PASS |
| Temporary file cleanup | `finally: file.close()`; `mkstemp` cleanup on failure (`documents.py:102-107`, `storage.py:61-66`) | PASS |
| Failed metadata persistence | Rollback + unreferenced-binary reconciliation (`service.py:254-266`) | PASS |
| Atomic replacement | `os.replace` (`storage.py:60`) | PASS |
| Content-addressed storage | `{hash[:2]}/{hash}.pdf` (`storage.py:35-71`) | PASS |
| Concurrent upload/delete | PostgreSQL advisory xact lock or process-local stripes (`service.py:24-30,109-124`) | PASS |

### Finding F-05 (LOW) — read-authorization helper silently allows `user=None` for patient documents

- **Severity:** LOW (defense-in-depth).
- **File:** `backend/documents/service.py:52-61`.
- **Evidence:** `if document.patient_id:` then only raises when `user is not None and not check...`; a `None` user returns success.
- **Impact:** none currently reachable: every document API route and every internal caller passes an authenticated user (`documents.py`, `ingestion/service.py:98,313`, `jobs/service.py:178,423`, `research/service.py:73`). It would become a bypass if a future route called `get_document` without a user dependency.
- **Remediation:** raise `AuthorizationError` when `user is None` for patient-linked documents.
- **Status:** Confirmed (not currently exploitable).

---

## 10. PDF restoration audit

`backend/demo/restore.py` and `demo_data/documents/` were inspected and exercised independently.

| Check | Evidence | Result |
| :--- | :--- | :--- |
| All five files exist | `demo_data/documents/*.pdf` (5 files, 1,184–1,203 bytes) | PASS |
| Valid PDFs | Every file begins `%PDF-`; PyMuPDF opened each and extracted page 1 | PASS |
| Synthetic content only | Extracted text is a title plus "CONFIDENTIAL SYNTHETIC DATA - FOR DEMONSTRATION ONLY" | PASS |
| Hashes match seeded metadata | Seeder hashes the same curated bytes and stores `{sha[:2]}/{sha}.pdf` (`seed_demo_data.py:443-462`) | PASS |
| Relative, adapter-compatible paths | Content-addressed relative POSIX path; `DocumentStorage.get_absolute_path` accepts it | PASS |
| Missing files restored | Independent simulation: first run `restored=5` | PASS |
| Existing files never overwritten | Wrote a sentinel into an existing path; restore left the bytes unchanged | PASS |
| Existing files never deleted | No delete call exists; simulation kept all files/rows | PASS |
| No metadata invented | Missing Document row → `missing_metadata`, nothing created; row count unchanged | PASS |
| Hash mismatch skipped and logged | `hash_mismatch=1` with a warning | PASS |
| Legacy paths handled | Non-content-addressed path → `legacy_path=1` with a warning | PASS |
| No duplicate records | Document count stayed 5 across repeated restores | PASS |
| Startup restricted to demo deployments | Guarded by `settings.DEMO_ACCOUNTS_ENABLED` (`main.py:63-74`) | PASS |
| Idempotent | Second run `already_present=5, restored=0` | PASS |

The simulation used an isolated in-memory SQLite database and a temporary storage directory. **It is a temporary-directory simulation, not a real Render restart test.**

### Finding F-03 (MEDIUM) — only half of the seeded demo documents are restorable, and curated PDFs are placeholders

- **Severity:** MEDIUM (demo fidelity / broken download after restart, not a security issue).
- **Files:** `scripts/seed_demo_data.py:213-427` (10 documents seeded) vs `backend/demo/restore.py:48-79` (5 curated entries).
- **Evidence:** Documents "Thoracic Oncology Clinical Follow-Up Note", "Hospital Admission Intake Record (2021)", "Emergency Department Encounter Note (2023)", "EMPEROR-Reduced…" and "DAPA-CKD…" are generated at seed time and have no repository asset. After an ephemeral restart their binaries are gone permanently while their metadata remains, so download returns 404 `FILE_MISSING`. Separately, each curated PDF contains only a title and a synthetic banner; the seeded chunk text is richer than the PDF bytes.
- **Impact:** a demo visitor may see documents that cannot be opened after a restart; downloaded PDFs do not reflect the cited chunk text.
- **Remediation:** curate the remaining PDFs under `demo_data/documents` (and add them to `DEMO_DOCUMENTS`), or mark non-restorable documents in the UI; generate the curated PDFs from the same page text as the chunks.
- **Status:** Confirmed.

### Finding F-13 (INFO) — curated PDFs are minimal placeholders

- **Severity:** INFO.
- **File:** `demo_data/documents/*.pdf`.
- **Evidence:** one page, ~1.2 KB, title + synthetic banner.
- **Impact:** acceptable for a demo; not a realistic document.
- **Remediation:** optional richer synthetic content.
- **Status:** Confirmed.

---

## 11. Qdrant recovery audit

| Check | Evidence | Result |
| :--- | :--- | :--- |
| Expected collection | `QDRANT_COLLECTION_NAME` default `patient360_chunks` (`config.py:65`; `render.yaml:52-53`) | PASS |
| 384 dimensions / Cosine | `EMBEDDING_DIMENSIONS=384`; `VectorParams(size=self.embedder.dimensions, distance=Distance.COSINE)` (`store.py:143-153`) | PASS |
| Safe initialization | Creates only when absent and non-production; in production a missing collection raises 503 (`store.py:132-138`) | PASS |
| Existing collection not recreated | `exists` check (`store.py:129-131`); no delete/recreate path | PASS |
| Ownership metadata in payloads | `patient_id`, `document_id`, `doc_title`, etc. (`store.py:191-203`); chunk metadata carries `patient_id` (`chunker.py:151-158,196-203`) | PASS |
| Deleted documents cannot be retrieved | SQL revalidation drops deleted/reassigned chunks (`retrieval/service.py:72-126`); delete removes vector chunks (`documents/service.py:348-356`) | PASS |
| Cross-patient retrieval prevented | Dense filter + per-patient BM25 + SQL revalidation. **Exception: F-01 route when `patient_id` is omitted.** | FAIL (see F-01) |
| SQL authoritative | Revalidation against `document_chunks`/`documents` (`retrieval/service.py:88-114`) | PASS |
| Empty-collection sync | `resync_demo_vectors` upserts when `vectors_count` is 0 (`restore.py:218-226`) | PASS |
| Partial/stale state detection | Only empty/non-empty is checked; partial loss requires manual `--force-vectors` | PASS WITH LIMITATIONS |
| No duplicate points | Point id = chunk id; upsert is idempotent (`store.py:204-206`) | PASS |
| Same embedding model/dimensions | `BAAI/bge-small-en-v1.5`, 384 (`config.py:70-71`) | PASS |
| Unavailable Qdrant fails safely | Production connection raises 503 (`store.py:90-97`); restore logs and returns 0 (`restore.py:224-226,245-252`) | PASS |
| `--force-vectors` reviewed | `restore.py:262-271` → `force=True` bypasses the non-empty check; still upsert-only, no delete | PASS |

Live Qdrant Cloud verification: **UNVERIFIED** (no credentials; external cluster not accessed).

### Finding F-12 (INFO) — existing collection configuration is not validated

- **Severity:** INFO.
- **File:** `backend/vector/store.py:123-175`.
- **Evidence:** if the collection already exists, its vector size and distance are never compared with the embedder configuration; payload indexes are only created on creation.
- **Impact:** a mis-provisioned collection would fail at query time rather than startup.
- **Remediation:** read `get_collection` and assert size 384 / Cosine (and warn about missing payload indexes) at startup.
- **Status:** Confirmed.

---

## 12. RAG and agent workflow audit

Pipeline inspection: ingestion (`ingestion/service.py`, `chunker.py`), OCR (`ingestion/ocr.py`), embeddings (`vector/embeddings.py`), dense (`vector/store.py`), BM25 (`retrieval/bm25.py`), RRF (`retrieval/rrf.py`), optional reranker (`retrieval/reranker.py`), SQL revalidation (`retrieval/service.py`), prompt (`rag/prompt.py`), LLM (`rag/llm.py`), citations (`rag/citations.py`), safety (`rag/safety.py`), agent graph (`agents/graph.py`), HITL gate, and persistence (`agents/service.py`).

| Check | Evidence | Result |
| :--- | :--- | :--- |
| RAG works with synthetic demo documents | `tests/integration/test_rag_pipeline.py` (4 tests) executed and passed | PASS (mock LLM path) |
| Citations point to actual sources | Verifier matches citations against retrieved `(document_id, page)` pairs (`citations.py:63-98`); unmatched → unsupported | PASS |
| Deleted documents cannot be cited | Retrieval revalidation before prompt; deleted chunks dropped | PASS |
| Cross-patient evidence cannot enter prompts | Patient-filtered retrieval + SQL revalidation (except F-01, which is a separate endpoint and does not feed the RAG prompt) | PASS |
| Empty retrieval abstains | `rag/service.py:71-110` returns a safe abstention without calling the LLM | PASS |
| Unsupported answers not invented | Citation verification marks unsupported claims; abstention phrases recognized (`citations.py:16-21,58-61`) | PASS WITH LIMITATIONS (heuristic overlap, not entailment) |
| Prompt injection in documents | Untrusted-content delimiters and a system rule to ignore embedded instructions (`prompt.py:7-15,45-50`); query-level detection/sanitization (`rag/service.py:56-59`). No guarantee against a determined injection. | PASS WITH LIMITATIONS |
| Agent tools enforce authorization | Every tool calls `check_user_patient_access` (`agents/tools.py:27,62,100,138`) | PASS |
| Sensitive actions need human approval | Graph pauses at `gate` with `awaiting_approval` (`agents/graph.py:266-321,432-435`); `review_run` requires write access and forbids patient role (`agents/service.py:244-267`) | PASS |
| Bounded loops/timeouts | Hard max 5 iterations and 30 s timeout (`agents/service.py:159`, `graph.py:28-37`) | PASS |
| LLM failures handled safely | Provider exceptions are not swallowed in RAG; API error handlers return controlled responses | PASS WITH LIMITATIONS |
| Mock clearly distinguished | `execution_mode="offline"` when provider is `mock` (`rag/service.py:107-108,193`) | PASS |

LLM execution modes actually verified in this audit: **mock provider only** (via the test suite). Live Gemini and live Ollama were **not** executed (no paid calls; `RUN_LIVE_INFRA_TESTS` not set).

### Finding F-09 (LOW) — evaluation "benchmark" is a deterministic simulation, open to any authenticated user

- **Severity:** LOW.
- **Files:** `backend/evaluation/runner.py:162-311`, `backend/api/v1/evaluation.py:24-85`.
- **Evidence:** `_evaluate_single_item` scores the frozen dataset's `mock_context`/golden ids with `time.sleep`; it never queries PostgreSQL or the real retrieval pipeline. Any authenticated user can trigger runs and read all run results.
- **Impact:** the "50-item quality evaluation laboratory" measures the harness, not the deployed RAG; unprivileged users can consume CPU and see benchmark results.
- **Remediation:** label it clearly as a simulated harness, or execute the real retrieval path behind an admin-only route.
- **Status:** Confirmed.

---

## 13. PostgreSQL and migration audit

| Check | Evidence | Result |
| :--- | :--- | :--- |
| Single Alembic head | `alembic heads` → `3f7a9c1d2e40 (head)` | PASS |
| Linear history | 5 revisions: `<base>` → `d676e66d42c9` → `c9d29162d685` → `81482697eea8` → `9a1b2c3d4e5f` → `3f7a9c1d2e40` | PASS |
| Foreign keys | Models (`Document.patient_id` → patients, `IngestionJob.document_id` → documents, `UserPatientPermission` → users/patients, `TokenRevocation` independent) | PASS |
| Indexes / unique constraints | e.g. `mrn_synthetic` unique, `uq_user_patient`, `active_document_id` unique, hash/status indexes | PASS |
| Token revocation table | `backend/models/token_revocation.py` + migration `9a1b2c3d4e5f` | PASS |
| Job lease schema | `lease_owner`, `lease_expires_at`, `active_document_id` + migration `3f7a9c1d2e40` | PASS |
| Document ownership schema | `documents.patient_id` nullable with `ON DELETE SET NULL` + `is_deleted` | PASS |
| Metadata parity | Fresh isolated SQLite: `alembic upgrade head` exit 0, then `alembic check` → "No new upgrade operations detected" (exit 0) | PASS (isolated) |
| Against configured local PostgreSQL | `alembic check` exit 1: `RuntimeError: Configured database connection failed` (local DB not running) | UNVERIFIED |

Neon requirements: TLS via `sslmode=require` is documented (`PRODUCTION_ENVIRONMENT_VARIABLES.md:19`); pooled connection URL documented; SQLAlchemy uses `pool_pre_ping`, pool 5 + overflow 10, recycle 300 s (`database.py:46-51`). Connection limits must be checked against the Neon plan at setup time.

Backup documentation exists (`PHASE_9D...md §7`, `DEPLOYMENT.md`); no automated backup is configured. Neon Free provides a 6-hour restore window and one manual snapshot; Qdrant Free provides manual API snapshots only; PDFs live in Git; vectors are rebuildable. See section 19.

---

## 14. Background job audit

| Requirement | Evidence | Result |
| :--- | :--- | :--- |
| DB-backed active-document uniqueness | `active_document_id` unique while active (`models/job.py:30-34`) | PASS |
| Atomic claim | Conditional `UPDATE ... WHERE status='queued'` (`jobs/service.py:313-340`) | PASS |
| Lease ownership | `lease_owner` checked on renew and completion (`service.py:228-248,353-371`) | PASS |
| Heartbeat | Daemon thread renews every `INGESTION_JOB_HEARTBEAT_SECONDS` (`service.py:251-283,343`) | PASS |
| Lease expiry / recovery | `recover_stale_jobs` is lease-aware (`service.py:50-140`) | PASS |
| Idempotent retry | Atomic reset, IntegrityError reconciliation (`service.py:433-501`) | PASS |
| Missing user handling | Job → `dead_letter` (`service.py:297-307`) | PASS |
| Permission enforcement | `get_document` + `ensure_document_write_access` (`service.py:178-179,440`) | PASS |

### Finding F-08 (LOW) — in-process executor has no shutdown drain

- **Severity:** LOW.
- **File:** `backend/jobs/service.py:28,143-160`.
- **Evidence:** a module-level `ThreadPoolExecutor(max_workers=4)`; the lifespan shutdown does not wait for or cancel running jobs.
- **Impact:** a redeploy can interrupt an ingestion; the lease-aware recovery marks it failed and allows retry, but the work is lost.
- **Remediation:** drain or cancel the executor on shutdown, or move to a durable queue.
- **Status:** Confirmed.

One Render worker is sufficient for this architecture because jobs are claimed atomically and leases prevent double execution. With multiple replicas, the remaining issues would be the per-process rate limiter (section 15), BM25 in-memory indexes per process, and the local-filesystem storage adapter (each instance would need shared storage). The job queue itself is already cross-process safe.

---

## 15. Rate-limiting audit

| Scope | Evidence | Result |
| :--- | :--- | :--- |
| Demo login | `enforce_rate_limit(scope="auth:demo-login")` (`auth.py:524-529`) | PASS |
| Normal login | `scope="auth:login"` (`auth.py:278-283`) | PASS |
| RAG | `scope="rag:query"` (`rag.py:37-42`) | PASS |
| OTP | Separate in-memory limiter (`auth.py:127-147`) | PASS |
| Trusted proxy handling | X-Forwarded-For only when the socket peer is in `TRUSTED_PROXY_IPS`; right-most untrusted hop chosen (`rate_limit.py:110-138`) | PASS |
| Per-process state | Thread-safe sliding window in process memory (`rate_limit.py:27-80`) | PASS WITH LIMITATIONS |

### Finding F-07 (LOW) — single shared bucket on Render, and some routes unthrottled

- **Severity:** LOW.
- **Files:** `backend/core/rate_limit.py:27-80`, `render.yaml:17-22,77-78`, `backend/api/v1/auth.py:335-367`, `backend/api/v1/agents.py`.
- **Evidence:** on Render the socket peer is the platform proxy; with `TRUSTED_PROXY_IPS` empty (safe default) every user shares one key, so per-client fairness is lost and one abusive client can 429 everyone. Counters are per process, so replicas multiply the effective limit. `/auth/refresh` and agent runs are not rate-limited.
- **Impact:** DoS/fairness risk, not a bypass of authentication.
- **Remediation:** configure the actual Render proxy ranges if they can be pinned, use a shared limiter for multi-instance, and add limits to refresh/agent routes.
- **Status:** Confirmed.

---

## 16. Frontend security audit

| Control | Evidence | Result |
| :--- | :--- | :--- |
| Backend API headers | CSP, nosniff, frame denial, referrer, permissions, HSTS in production (`main.py:110-136`) | PASS |
| Docker/nginx SPA headers | CSP, HSTS, frame denial, nosniff, referrer, permissions (`deployment/nginx/nginx.conf:30-40`, `nginx.conf.template:21-28`) | PASS (Docker topology) |
| Vercel SPA headers | `frontend/vercel.json` contains only framework/build/output/rewrites — no `headers` block | FAIL (F-02) |
| CORS | Explicit origins; production validator rejects `*`, HTTP and loopback (`config.py:146-170`) | PASS |
| Auth lifecycle | Token in localStorage, 401 event clears state (`AuthContext.tsx:24,63-69`, `api.ts:146-150`) | PASS WITH LIMITATIONS |
| Protected routes | Frontend rendering is conditional; every backend route enforces auth | PASS |
| API client | Centralized `apiRequest`/`apiBlob`, timeouts, abort, error parsing (`api.ts:114-211`) | PASS |
| Token storage | Access token in `localStorage` | PASS WITH LIMITATIONS (F-10) |
| Session expiry | 401 clears auth; server enforces `exp` | PASS |
| Demo login UI | Five personas, synthetic-data notice (`LoginModal.tsx:43-56`) | PASS |
| Temporary-upload warning | `DocumentList.tsx` banner + `DocumentUploadModal.tsx` warning | PASS |
| Synthetic-data warning | Login modal and document list | PASS |
| npm production dependencies | `npm audit --omit=dev` → 0 vulnerabilities | PASS |
| npm all dependencies | 8 vulnerabilities (4 moderate, 1 high, 3 critical), dev-only tooling | PASS WITH LIMITATIONS (F-11) |

### Finding F-02 (MEDIUM, CONFIRMED) — no security headers on the Vercel frontend target

- **Severity:** MEDIUM.
- **File:** `frontend/vercel.json` (no `headers` section); headers exist only in `deployment/nginx/*`.
- **Evidence:** the zero-cost topology serves the SPA from Vercel Hobby, where nginx is not present. Vercel does not inherit the nginx configuration. Phase 9C itself recommended "add CSP/HSTS headers in Vercel configuration" (its §287).
- **Impact:** the static SPA response lacks CSP, frame denial, nosniff and referrer policy; combined with localStorage tokens, a successful XSS would be unmitigated by CSP. The backend's JSON responses remain protected by its own headers.
- **Remediation:** add a `headers` block to `frontend/vercel.json` mirroring the nginx policy (adjust `connect-src` to the Render origin), then verify after deployment.
- **Status:** Confirmed (deployed response UNVERIFIED because no deployment exists).

### Finding F-10 (LOW) — token in localStorage and no refresh-token rotation

- **Severity:** LOW.
- **Files:** `frontend/src/features/auth/AuthContext.tsx:24,93,107,126`, `backend/api/v1/auth.py:335-367`.
- **Evidence:** access token persisted in `localStorage`; refresh returns the same refresh token.
- **Impact:** XSS can exfiltrate tokens; a stolen refresh token remains valid until expiry or logout.
- **Remediation:** consider httpOnly cookie storage or at least rotation with reuse detection.
- **Status:** Confirmed.

### Finding F-11 (LOW) — development-only npm vulnerabilities

- **Severity:** LOW.
- **Evidence:** `npm audit` → 8 vulnerabilities (4 moderate, 1 high, 3 critical); `npm audit --omit=dev` → 0. They are in the test/build toolchain (e.g. `tinypool`/vitest chain).
- **Impact:** no production bundle exposure; developer machine risk.
- **Remediation:** upgrade dev tooling in a separate maintenance change (not in this audit).
- **Status:** Confirmed.

---

## 17. Hosting configuration audit

| Component | Intended | Repository evidence | Result |
| :--- | :--- | :--- | :--- |
| Backend | Render Free | `render.yaml`: `plan: free`, `--workers 1`, health check, no disk | PASS |
| Frontend | Vercel Hobby | `frontend/vercel.json` (vite, dist, rewrites to `patient360-backend.onrender.com`) | PASS WITH LIMITATIONS (F-02) |
| PostgreSQL | Neon Free | `DATABASE_URL` synced from dashboard; TLS documented | PASS (external setup required) |
| Qdrant | Qdrant Cloud Free | `QDRANT_URL`/`QDRANT_API_KEY` synced; collection name set | PASS (external setup required) |
| LLM | Gemini Free / Mock / Ollama | `LLM_PROVIDER=gemini`, `gemini-2.5-flash-lite`, `ALLOW_MOCK_IN_PRODUCTION=false` | PASS |
| PDF storage | Render ephemeral | `STORAGE_MODE=ephemeral`, `/tmp/patient360_documents`, acknowledged | PASS |

No mandatory paid dependency was found: no R2, S3, paid object storage, paid email provider, paid database or paid vector plan appears in code, requirements or the Render blueprint. The only optional paid path is the documented `/var/data` disk on a paid Render plan, which is not enabled.

### Finding F-04 (MEDIUM) — production Compose retains weak default credentials

- **Severity:** MEDIUM (Docker topology; not the Render zero-cost path).
- **File:** `deployment/docker-compose.prod.yml:7-9,54-56`.
- **Evidence:** `POSTGRES_PASSWORD` defaults to a known value and `QDRANT_API_KEY` defaults to `change_me_qdrant_api_key`; `DATABASE_URL` is built from them. `SECRET_KEY` and `GEMINI_API_KEY` are required (no default), so a missing secret fails startup, but a forgotten DB password would silently use the weak default.
- **Impact:** if the Compose stack is deployed without overrides, the database is reachable on the internal network with a known password.
- **Remediation:** make `POSTGRES_PASSWORD` and `QDRANT_API_KEY` required (`${VAR:?message}`) and remove the defaults.
- **Status:** Confirmed.

Other hosting observations: Render Free may restart the service at any time; `/tmp` is lost on spin-down (every 15 idle minutes). This is consistent with the ephemeral design (`render.yaml:6-10`).

---

## 18. Zero-cost provider verification

Checked against official provider documentation on **2026-12-16**. Quotas change; these are the limits observed today.

| Provider | Official URL | Applicable free-tier limits | Conditions | Verified |
| :--- | :--- | :--- | :--- | :--- |
| Render | https://render.com/docs/free | Free web services spin down after 15 min idle (~1 min cold start); ephemeral filesystem lost on redeploy/restart/spin-down; no persistent disks; 750 instance-hours per workspace per month; single instance; service may be restarted at any time. Free Render Postgres expires after 30 days (not used here). | No card needed for free services, but exceeding bandwidth/pipeline allowances can suspend or bill if a payment method exists. | YES |
| Neon | https://neon.com/docs/introduction/plans | Free $0: 100 projects, 10 branches/project, 100 CU-hours/project/month, autoscale to 2 CU, 1 GB storage/project (20 GB account total), 5 GB egress/project/month, scale-to-zero after 5 min (cannot disable), 6-hour instant restore history (up to 1 GB changes), 1 manual snapshot, 1-day monitoring. | Region/feature availability varies; exceeding a project's CU-hours suspends its compute until next period. | YES |
| Qdrant Cloud | https://qdrant.tech/documentation/cloud/create-cluster/ | Free cluster: 1 node, 0.5 vCPU, 1 GB RAM, 4 GB disk (~1M 768-dim vectors); no dedicated resources; manual API snapshots; suspended after 1 week inactive, deleted after 4 weeks if not reactivated. | Billing details require a credit card or marketplace subscription even for a free cluster (not charged). Limited region choice. | YES |
| Vercel | https://vercel.com/docs/plans/hobby | Hobby $0: 100 GB fast data transfer, 1M CDN requests, 1M function invocations, 4 CPU-hours active CPU, 360 GB-hours provisioned memory, 100 deployments/day, 45-min build. Hobby is intended for personal/non-commercial use; exceeding allowances pauses the team/features. | Git organization repositories may require a team; Hobby has non-commercial terms. | YES |
| Gemini | https://aistudio.google.com/docs/rate-limits and https://aistudio.google.com/docs/pricing | Free tier exists for `gemini-2.5-flash-lite`; Google does not publish a guaranteed numeric quota table — RPM/TPM/RPD are model/project specific and must be read in AI Studio. Free-tier content may be used to improve Google products. | Some projects need verification; limits are not guaranteed. | YES (availability), exact quotas UNVERIFIED |

Conclusion: the architecture is genuinely achievable at ₹0/month, but the free tiers are quota-bound, the Qdrant free cluster can be suspended/deleted after inactivity (vectors are rebuildable), and a card may be required on file for Qdrant even without charges. Free-tier eligibility does not mean unlimited usage.

---

## 19. Backup and recovery assessment

| Asset | Documented recovery | Actual automation |
| :--- | :--- | :--- |
| PostgreSQL metadata | Re-seed with `scripts/seed_demo_data.py`; manual `pg_dump` recommended (`PHASE_9D...md §7`) | None. Neon Free includes 6-hour instant restore and one manual snapshot, but no scheduled backup was configured. |
| Synthetic PDFs | Git (`demo_data/documents`) + startup restore | Repository only; 5 of 10 seeded documents are covered (F-03). |
| Qdrant vectors | Rebuilt from SQL chunks on empty collection or `--force-vectors` | Automatic at demo startup when empty; no backup needed. |
| Embeddings | Deterministic FastEmbed `BAAI/bge-small-en-v1.5` (384-dim) | Reconstructible. |

Documented backups are not automated backups. The demo data is intentionally disposable; that is an acceptable design for a synthetic demo but must not be described as durable.

---

## 20. Automated test results

All commands were run from `E:\project\Patient360` (frontend commands from `frontend/`) with the existing environment.

| # | Exact command | Exit | Counts | Notes |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `.\.venv\Scripts\python.exe -m ruff check .` | 0 | — | "All checks passed!" |
| 2 | `.\.venv\Scripts\python.exe -m mypy backend` | 0 | 102 files | "Success: no issues found in 102 source files" |
| 3 | `.\.venv\Scripts\python.exe -m pytest tests -q` | 0 | 329 results, 325 passed, 4 skipped, 0 failed | The local pytest output did not emit the usual final summary line; counts are from the progress line (329 result marks, 4 `s`) plus exit 0. Warnings: Starlette `BlockingPortal` deprecation; Qdrant client/server version check. |
| 4 | `pytest tests/integration/test_rag_pipeline.py tests/integration/test_research_pipeline.py tests/integration/test_agent_workflow.py tests/integration/test_auth.py tests/unit/test_adversarial_citations.py tests/unit/test_agent_approval_gate.py tests/integration/test_phase9c_remediation.py tests/integration/test_phase9d_zero_cost_deployment.py -q --junitxml=<temp>` | 0 | 56 tests, 0 failures, 0 errors, 0 skipped | JUnit XML verified. |
| 5 | `npm run type-check` (frontend) | 0 | — | `tsc --noEmit`, 0 errors |
| 6 | `npm test` (frontend) | 0 | 8 files, 24 tests passed | Vitest |
| 7 | `npm run build` (frontend) | 0 | — | JS 402.12 kB (gzip 92.44 kB), CSS 37.69 kB (gzip 6.95 kB) |
| 8 | `.\.venv\Scripts\python.exe -m alembic heads` | 0 | 1 head | `3f7a9c1d2e40 (head)` |
| 9 | `.\.venv\Scripts\python.exe -m alembic history` | 0 | 5 revisions | Linear chain |
| 10 | `.\.venv\Scripts\python.exe -m alembic check` | 1 | — | Local PostgreSQL unavailable (`RuntimeError: Configured database connection failed`). Parity against live Postgres: **UNVERIFIED**. No migration was run to repair it. |
| 11 | `alembic upgrade head` + `alembic check` with `DATABASE_URL=sqlite:///<fresh temp>` | 0 / 0 | — | "No new upgrade operations detected" (isolated parity check) |
| 12 | `npm audit --omit=dev` (frontend) | 0 | 0 vulnerabilities | Production deps clean |
| 13 | `npm audit` (frontend) | 1 | 8 vulnerabilities (4 moderate, 1 high, 3 critical) | Development-only toolchain |

The 4 skipped tests are the pre-existing live-gated tests (reported as SKIPPED, never counted as passed):

1. `tests/integration/test_phase2_live_infra.py:71`
2. `tests/integration/test_phase2_live_infra.py:129`
3. `tests/integration/test_phase3_live_services.py:45`
4. `tests/integration/test_phase9a2_storage_integrity.py:581`

Independent reproductions outside the test suite: unfiltered vector search across two synthetic patients (F-01) and the five-document restoration simulation (section 10).

---

## 21. Final deployment checklist

### Application

- [x] **Five demo accounts work** — `DEMO_PERSONAS` has exactly five keys; `test_demo_login_all_five_roles` executed and passed.
- [x] **Demo authentication is secure within its design** — fixed server-side identity, no client-supplied role/id, unknown keys rejected, password login blocked for demo emails, rate-limited. Public admin persona access is by design.
- [x] **JWT logout and revocation work** — DB revocation of `jti`/`sid`; checked on every protected request.
- [x] **Research isolation works** — service-layer authorized query on every study operation; generic 404s.
- [ ] **Document ownership is enforced everywhere** — scoped document APIs pass, but `POST /vector/search` bypasses patient scoping when `patient_id` is omitted (F-01).
- [x] **RAG works** — mock-LLM pipeline tests executed and passed; live Gemini/Ollama unverified.
- [x] **Citations are valid** — citations verified against retrieved chunks; unsupported marked.
- [x] **HITL works** — approval gate; write access required; patient role forbidden.
- [x] **Admin privileges are restricted** — admin creation blocked for hospital_admin; patient deletion disabled in demo. (Hospital admin is broadly privileged by design, F-06.)

### Documents and vectors

- [x] **Five synthetic PDFs are valid** — `%PDF-` header and PyMuPDF parse.
- [x] **PDF restoration is idempotent** — independently reproduced.
- [x] **PDF download hashes match metadata** — restoration and seeding use the same content-addressed bytes; verified locally by construction. Deployed download: unverified.
- [x] **Qdrant collection configuration is correct** — code uses `patient360_chunks`, 384 dims, Cosine. Live collection: unverified.
- [x] **Vector recovery works** — empty-collection sync and `--force-vectors`; upsert-only, idempotent by chunk id. Live: unverified.
- [x] **Deleted documents cannot be retrieved** — SQL revalidation and vector deletion; RAG path verified.

### Hosting

- [x] **Render configuration is free-tier compatible** — `plan: free`, no disk, one worker, ephemeral acknowledged.
- [x] **Neon configuration is documented** — TLS/pooler URL and quotas recorded.
- [x] **Qdrant configuration is documented** — URL/key, collection, 384/Cosine, payload indexes.
- [x] **Vercel configuration is correct** — build/output/rewrites present. (Security headers missing: F-02.)
- [x] **No paid storage dependency exists** — no R2/S3/paid disk in the zero-cost path.
- [x] **Ephemeral storage warning is clear** — UI banners and readiness message.
- [x] **Environment variables are documented** — `.env.example`, `PRODUCTION_ENVIRONMENT_VARIABLES.md`, `render.yaml`.
- [x] **No secrets are exposed** — no tracked `.env`; only test placeholders matched secret-like patterns; only `VITE_API_URL` reaches the bundle.

### Operations

- [x] **Readiness endpoint is correct** — DB, Qdrant, storage (honest ephemeral), LLM, queue; 503 when degraded.
- [x] **Backup strategy is documented** — manual `pg_dump`, Git PDFs, rebuildable vectors.
- [x] **Recovery strategy is documented** — re-seed, restore binaries, re-sync vectors.
- [x] **Free-tier quotas are verified** — Render, Neon, Qdrant, Vercel checked today; Gemini limits marked unverified.
- [x] **No real patient data is used** — synthetic cohort and synthetic PDFs only.

Unchecked item: F-01 (vector search without `patient_id`).

---

## 22. Remaining blockers

| ID | Severity | Blocker | Status |
| :--- | :--- | :--- | :--- |
| F-01 | HIGH | `POST /api/v1/vector/search` without `patient_id` returns all patients' chunks to any authenticated user | Confirmed, reproduced |
| F-02 | MEDIUM | Vercel SPA has no CSP/frame/referrer/nosniff headers (nginx headers do not apply there) | Confirmed |
| F-03 | MEDIUM | 5 of 10 seeded demo documents are unrecoverable after an ephemeral restart; curated PDFs are placeholders | Confirmed |
| F-04 | MEDIUM | Compose production defaults for Postgres password and Qdrant key | Confirmed |

Only F-01 meets the criteria for a release blocker. F-02–F-04 should be fixed before or immediately after the first staging deployment.

---

## 23. Unverified items

- Live Render restart/spin-down behavior and actual `/tmp` loss (only a temporary-directory simulation was run).
- Live Qdrant Cloud collection configuration, payload indexes, and recovery (no credentials; external cluster untouched).
- Live PostgreSQL migration parity (`alembic check` failed only because the local DB was unavailable; isolated SQLite parity passed).
- Live Gemini or Ollama generation (no paid calls; live tests skipped). Only the mock LLM path was verified.
- Deployed Vercel response headers and deployed Render readiness response.
- Deployed PDF download hash comparison.
- Exact Gemini free-tier RPM/TPM/RPD for the configured model (Google directs users to AI Studio; no guaranteed public numbers).
- Real-world behavior of npm dev-toolchain vulnerabilities (audit is static).

---

## 24. Recommended remediation sequence

1. **Fix F-01 (blocking).** Make `patient_id` required in `VectorSearchRequest` (matching `HybridSearchRequest`), or pass an authorized patient-id filter for privileged unfiltered search. Add a regression test: patient persona, no `patient_id` → 400/403 or only own chunks; another patient's id → 403; admin without id → allowed only if explicitly intended.
2. **Re-run** Ruff, MyPy, the full pytest suite and the frontend gates.
3. **Fix F-02.** Add a `headers` block to `frontend/vercel.json` (CSP with `connect-src` for the Render origin, HSTS, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`), then verify after deployment.
4. **Fix F-04.** Require `POSTGRES_PASSWORD` and `QDRANT_API_KEY` with `${VAR:?}` in `docker-compose.prod.yml`.
5. **Address F-03.** Curate the remaining demo PDFs and register them in `DEMO_DOCUMENTS`, or visibly mark non-restorable documents; optionally regenerate curated PDFs from the chunk text.
6. **Optional hardening:** F-05 (`user=None` fail-closed), F-12 (validate existing Qdrant collection), F-09 (label evaluation as simulated / admin-only), F-07 (shared limiter and more throttled routes), F-08 (executor shutdown drain).
7. **Then perform the external setup** (Neon project, Qdrant cluster/collection/indexes, Render env vars, one-time seeding, Vercel project) and verify `/health/ready`, five demo logins, a curated PDF SHA-256 download, and one grounded RAG query.
8. Keep `DEMO_ACCOUNTS_ENABLED=false` for anything that is not a synthetic public demo.

---

## 25. Explicit release recommendation

**NOT READY.**

One HIGH-severity cross-patient data exposure remains: `POST /api/v1/vector/search` returns chunks from every patient when `patient_id` is omitted, to any authenticated user. The task's own criteria define NOT READY as "one or more critical or high-severity security or reliability issues remain", and the product's central isolation guarantee is broken by this route.

Everything else is in good shape for a controlled zero-cost staging deployment: the free-tier architecture is configured and honest, the demo restoration is safe and idempotent, the RAG/agent/HITL paths are bounded and authorization-aware, and all local gates pass. Once F-01 is fixed and retested (and ideally F-02–F-04 addressed), the project can move to **READY FOR CONTROLLED ZERO-COST STAGING** subject to the external setup steps and the documented free-tier limitations.

---

*This report is the only repository artifact created by Phase 9E. No application source, test, configuration or prior report was modified.*
