# Patient360 — Phase 9A.2: Critical Cross-Patient PDF Deletion Fix

**Date:** 2026-12-16
**Project Directory:** `E:\project\Patient360`
**Branch:** `main`
**Base Commit:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`
**Scope:** Remediate the CRITICAL finding R4-5 from `PHASE_9A1_SECURITY_REVIEW_REPORT.md`.
**Verdict:** **FIX VERIFIED**

No commit, stage, push, or deployment was performed. No existing PDF, database, container, volume, or backup was deleted. No destructive migration was required or run.

---

## 1. Root Cause

Documents are stored at a global, content-addressed path:

```text
{sha256[:2]}/{sha256}.pdf
```

`Document.file_path` and `Document.file_hash_sha256` are indexed but **not unique**, and upload deduplication is scoped only to `(file_hash_sha256, patient_id)`. Two documents — including documents belonging to **different patients** — therefore legitimately share one physical PDF.

`delete_document` soft-deleted the document row and then unlinked `doc.file_path` unconditionally. Deleting patient A's document could therefore physically remove the binary still referenced by patient B's active document.

The same class of defect existed in two additional physical-removal paths:

- Upload rollback: when metadata persistence failed, `upload_document` unlinked the content-addressed path unconditionally, which could remove another patient's already-active binary.
- Patient cascade purge (`backend/patients/deletion.py`): it unlinked files before the database purge committed and used `Path(doc.file_path)` (relative to the process CWD rather than the storage root), so it was both unreliable and reference-blind.

---

## 2. Original Vulnerable Behavior (reproduced in Phase 9A.1)

Two documents for different patients, identical bytes, through the real `upload_document` service:

```text
patient1_doc= 133b5c77-450e-4d84-9f58-80f0c534b2cc
patient2_doc= 90342b2b-a1c1-4ace-b08c-dabebc587124
dup_flags= False False
same_file_path= True path= 2a/2ab94463e399ce58a21df28c88b429dd6c64637faadd1de7d8d44f10e4132415.pdf
binary_exists= True
after_delete_of_patient1_doc_binary_exists= False
patient2_doc_still_active= 1
```

Result: patient 2's document remained active in the database while its PDF was physically gone (download → `404 FILE_MISSING`, re-ingestion → `FILE_MISSING`). The defect was a cross-tenant data-integrity/availability vulnerability and was reproducible by a user with write access to only patient A.

---

## 3. Chosen Design and Why

The database `documents` table is the single source of truth for whether a binary is referenced. The fix makes every physical reclamation **reference-aware** and executes it inside a content-hash critical section.

### 3.1 Reference-aware reclamation

New service function `delete_binary_if_unreferenced(db, storage, file_path, file_hash)`:

1. Acquires the per-content critical section.
2. Counts `Document` rows with the same `file_path` and `is_deleted = False`.
3. If any active row exists, **retains** the binary and returns `False`.
4. If none exists, unlinks the binary and returns `True`.
5. Missing files and unlink failures return `False`; they never raise into the soft-delete flow.

`delete_document` now calls this helper instead of `storage.delete_file(...)`.

### 3.2 Cross-instance serialization

For PostgreSQL (the production database) the critical section is a **transaction-scoped advisory lock**:

```sql
SELECT pg_advisory_xact_lock(CAST(:lock_id AS bigint))
```

`lock_id` is a stable signed 64-bit value derived from SHA-256 of the content hash. The lock is released automatically on commit/rollback, so pooled connections cannot leak it. This serializes the "reference check + unlink" against the "save binary + insert row + commit" sequence of every application instance — not just the current process.

For SQLite (dev/test) the critical section is a fixed-size array of 256 process-local re-entrant lock stripes, matching the existing ingestion-service locking pattern. Memory is bounded, and the same content hash always maps to the same stripe. Multi-process SQLite deployments sharing a storage directory are not supported (production configuration requires PostgreSQL).

### 3.3 Upload locked with deletion

`upload_document` now performs `save_file` + metadata insert + commit **inside** `binary_write_lock(db, file_hash)`:

- A concurrent delete either commits before the upload acquires the lock (sees no row, unlinks, then the upload re-writes the file), or
- the upload commits first (row visible), and the delete's reference check sees it and retains the file.

This closes the exact race that made unconditional unlink unsafe.

### 3.4 Upload rollback is reference-aware

When metadata persistence fails, `upload_document` rolls back and calls `delete_binary_if_unreferenced` rather than `storage.delete_file`. A failed upload can no longer remove a binary that another active document (for any patient) still references.

### 3.5 Patient cascade purge reordered and made reference-aware

`cascade_delete_patient` now:

1. Captures the `(file_path, file_hash)` pairs before deleting rows.
2. Commits the relational cascade first (events, permissions, documents, patient).
3. Resolves the configured storage backend **after** the commit, tolerating storage unavailability.
4. Reclaims each captured binary via `delete_binary_if_unreferenced`.

Consequences: a shared binary is retained for the surviving patient, a database failure can no longer precede file deletion, and a storage outage cannot mask an already-committed GDPR purge.

### 3.6 Path compatibility preserved

The path scheme (`{hash[:2]}/{hash}.pdf`), upload deduplication, download behavior, and ingestion paths are unchanged. No schema change or migration is needed.

---

## 4. Files Changed

| File | Change |
| :--- | :--- |
| `backend/documents/service.py` | Added `binary_write_lock`, `delete_binary_if_unreferenced`, content-hash advisory/stripe locking, reference counting, and safe unlink. `upload_document` now writes and commits under the lock and reconciles failures by reference. `delete_document` now reclaims only when unreferenced. |
| `backend/patients/deletion.py` | Physical cleanup moved after the relational commit; uses the configured storage backend and `delete_binary_if_unreferenced`; deduplicates paths; storage failures are logged without masking the purge. |
| `tests/integration/test_phase9a2_storage_integrity.py` | New regression suite (Tests A–F) plus an opt-in live PostgreSQL test. |

No other tracked file was reverted or altered by this phase. The Phase 9A changes remain intact. The only newly modified tracked file is `backend/patients/deletion.py`; `backend/documents/service.py` was already part of the Phase 9A working tree.

---

## 5. Concurrency and Transaction Safety

### Inventory of physical-removal paths after the fix

| Path | Protected by | Reference-aware |
| :--- | :--- | :--- |
| `delete_document` | advisory lock / stripe + DB count | Yes |
| `upload_document` rollback | advisory lock / stripe + DB count | Yes |
| `cascade_delete_patient` | advisory lock / stripe + DB count | Yes |
| `storage.save_file` temp cleanup | temp file only | N/A |
| Health-check temp file | health endpoint temp file | N/A |

### Interleaving analysis (PostgreSQL)

- **Delete D vs upload U, same content**
  - D lock first: count = 0 → unlink → release. U then saves the file and commits. File exists for U.
  - U lock first: save → insert → commit (releases lock). D then counts U's committed row → retains.
- **Two deletes D1/D2 sharing the binary**
  - Both soft-deletes commit independently. Whichever reclaim runs first either sees the other active row (retains) or sees none (unlinks). The other then unlinks a missing file (no-op). No active row is ever left without its binary.
- **Upload rollback vs another upload/delete**
  - Rollback ends the first transaction (releasing the advisory lock). The reclaim re-acquires the lock and re-counts. A concurrent uploader either committed (retained) or has not yet saved (it saves only after acquiring the lock), so the file cannot be lost.
- **Patient cascade vs upload/delete of the same content**
  - Cascade commits its row deletions first, then takes the lock to reclaim. A concurrent upload is serialized by the same lock: it either lands after reclamation (re-creates the file) or before the count (retains it).
- **Crash windows**
  - Crash after `save_file` but before metadata commit: orphan binary, no row references it; safe (disk-only).
  - Crash after soft-delete commit but before unlink: orphan binary, no active row references it; safe (disk-only).
  - Crash during unlink: the binary is either present or absent; no active row can point at a removed binary because reclamation only runs when the count is zero.

### Transaction boundaries

- Soft-delete and SQL chunk purge remain in one transaction and commit before reclamation.
- `delete_binary_if_unreferenced` requires the caller to have committed the soft-delete already; this is documented and satisfied by all callers.
- Reclamation never deletes a file before the authoritative DB state is committed.
- In PostgreSQL, the advisory lock is transaction-scoped and cannot outlive the request/connection.

### SQLite concurrency

The SQLite branch uses the same reference count under a process-local stripe lock. The offline threaded tests exercise the upload/delete race deterministically. Cross-*instance* correctness for SQLite is not guaranteed and is documented as unsupported; production uses PostgreSQL, where the advisory lock provides it.

---

## 6. Regression Tests and Exact Results

New file: `tests/integration/test_phase9a2_storage_integrity.py`.

| Test | Requirement | Scenario |
| :--- | :--- | :--- |
| `test_cross_patient_identical_content_survives_other_patient_delete` | Test A | Two patients, identical bytes, shared path; delete A; file remains; B is active and readable. |
| `test_other_patient_can_download_after_shared_document_delete` | Test A (API) | Same through the HTTP upload/download/delete endpoints; B's download returns the exact bytes. |
| `test_same_patient_duplicate_upload_is_idempotent_and_legacy_pair_is_safe` | Test B | Second upload is deduplicated; a legacy duplicate row sharing the binary survives deletion of the other; final reference reclaims it. |
| `test_last_active_reference_is_reclaimed` | Test C | Deleting the only document removes the binary and leaves no active reference. |
| `test_soft_deleted_reference_does_not_keep_binary_alive` | Test D | A soft-deleted row is not counted; the last active reference is reclaimed. |
| `test_filesystem_unlink_failure_keeps_document_and_file_consistent` | Test E | Simulated unlink failure: delete succeeds, file remains, no active row points at a removed file. |
| `test_delete_commit_failure_leaves_document_and_binary_intact` | Test E | Simulated DB commit failure: nothing is unlinked and the document stays active. |
| `test_upload_metadata_failure_does_not_delete_another_patients_binary` | Test E | Simulated metadata failure while uploading identical bytes for another patient; the existing patient's file is retained. |
| `test_concurrent_deletes_of_shared_binary_are_safe` | Test F | Two threads delete the two documents sharing one binary; no errors, no active reference remains, binary is reclaimed. |
| `test_upload_and_delete_race_never_leaves_active_document_without_binary` | Test F | Paused `save_file` forces the exact upload-vs-delete window; the uploader holds the lock; the deleter cannot unlink; the new active document remains readable. |
| `test_live_postgres_reference_aware_reclamation` | Test F (live) | Opt-in PostgreSQL test: advisory-lock path, retention while an active reference exists, concurrent reclamation from independent sessions. |

### Exact commands and results

Run from `E:\project\Patient360` with `.venv` (Python 3.11.9):

| Check | Command | Result |
| :--- | :--- | :--- |
| New Phase 9A.2 suite | `python -m pytest tests/integration/test_phase9a2_storage_integrity.py -v` | **10 passed, 1 skipped, 1 warning in 5.89s** (skip = opt-in live test) |
| Targeted storage/document regressions | `python -m pytest tests/unit/test_storage.py tests/integration/test_phase9a_hardening.py tests/integration/test_phase5_1_remediation.py tests/integration/test_security_lifecycle.py -v` | **26 passed, 1 warning in 6.63s** |
| Full offline suite | `python -m pytest` | **270 passed, 4 skipped, 2 warnings in 35.48s** |
| Ruff | `python -m ruff check backend tests` | **All checks passed!** |
| MyPy | `python -m mypy backend` | **Success: no issues found in 100 source files** |
| Live PostgreSQL reclamation test | `RUN_LIVE_INFRA_TESTS=1 python -m pytest tests/integration/test_phase9a2_storage_integrity.py::test_live_postgres_reference_aware_reclamation -v` | **1 passed, 1 warning in 1.95s** |
| Existing live infra suite | `RUN_LIVE_INFRA_TESTS=1 python -m pytest tests/integration/test_phase2_live_infra.py` | **5 passed, 2 warnings in 29.57s** |

The 4 skipped tests are the opt-in live tests (`RUN_LIVE_INFRA_TESTS=1`): three pre-existing and the new PostgreSQL test. The offline suite grew from the Phase 9A baseline of `260 passed, 3 skipped` to `270 passed, 4 skipped`, exactly +10 passing tests and +1 opt-in live test. No test was weakened, skipped, or suppressed to obtain a pass.

The live PostgreSQL test was executed against the existing local development PostgreSQL instance using synthetic documents only; it created and removed its own rows and a temporary PDF. No migration, reset, or destructive operation was performed.

---

## 7. Remaining Limitations

These are explicitly out of scope for this focused remediation:

1. **Orphan binaries are retained after a crash.** A crash between `save_file` and metadata commit, or between soft-delete commit and unlink, can leave a file with no referencing row. It is never served because no active document points to it, so there is no data-integrity risk; only disk usage. A periodic sweeper could reclaim mtime-aged, unreferenced files.
2. **SQLite multi-process storage sharing is unsupported.** The process-local stripe lock serializes threads in one process; production requires PostgreSQL, where the advisory lock provides cross-instance serialization.
3. **Upload deduplication is still non-atomic** (no unique constraint on `(file_path)` or `(file_hash_sha256, patient_id)`). Concurrent same-patient uploads can still create duplicate rows. The new reference check keeps them safe (deleting one retains the shared binary), but the Phase 9A.1 R4-6 warning remains.
4. **Vector/BM25 cleanup remains best-effort** (Phase 9A.1 R4-8/R4-10). This fix addresses physical PDF integrity only.
5. **Advisory-lock identifier collisions** are theoretically possible across different content hashes (64-bit truncation). A collision only causes unrelated content operations to serialize; correctness is unaffected.
6. The live PostgreSQL test is opt-in because the offline suite must run without infrastructure.

---

## 8. Final Git Status

- Branch: `main`
- HEAD: `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`
- Staged files: **0**
- Modified tracked files: **22** (the 21 preserved Phase 9A files + `backend/patients/deletion.py`)
- Untracked files: the pre-existing phase reports and Phase 9A artifacts, plus `tests/integration/test_phase9a2_storage_integrity.py` and this report
- Commits / pushes / deployments: **none**

Final `git status --porcelain`:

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
 M backend/patients/deletion.py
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
?? PHASE_9A1_SECURITY_REVIEW_REPORT.md
?? PHASE_9A2_CRITICAL_STORAGE_FIX_REPORT.md
?? PHASE_9A_APPLICATION_HARDENING_REPORT.md
?? RELEASE_CHANGE_INVENTORY.md
?? alembic/versions/9a1b2c3d4e5f_add_token_revocations_table.py
?? backend/auth/revocation.py
?? backend/core/rate_limit.py
?? backend/models/token_revocation.py
?? tests/integration/test_phase9a2_storage_integrity.py
?? tests/integration/test_phase9a_hardening.py
?? tests/unit/test_rate_limit.py
```

All pre-existing untracked phase reports were preserved. No `reset`, `stash`, `clean`, `checkout`, or discard was performed. No secret or real patient data was introduced; all fixtures are synthetic.

---

## 9. Confirmation

- No commit was created.
- No files were staged.
- Nothing was pushed.
- Nothing was deployed.
- No database was reset or migrated (this fix requires no migration).
- No existing PDF, database, Docker volume, or backup was deleted.
- No external production service was contacted; the live checks used the local PostgreSQL/Qdrant services only.

---

## 10. Final Verdict

### **FIX VERIFIED**

The cross-patient PDF deletion vulnerability is remediated:

- A binary is unlinked only when no non-deleted document references it.
- Upload, delete, upload-rollback, and patient-cascade paths all use the same reference-aware primitive.
- PostgreSQL serializes the check-and-unlink against the write-and-commit with a transaction-scoped advisory lock, providing cross-instance correctness; SQLite uses bounded process-local stripes (single-process dev/test only).
- Existing storage paths, deduplication, downloads, and ingestion are unchanged.
- Ten new offline regression tests and one live PostgreSQL test pass; the full offline suite is `270 passed, 4 skipped`; Ruff and MyPy are clean.
