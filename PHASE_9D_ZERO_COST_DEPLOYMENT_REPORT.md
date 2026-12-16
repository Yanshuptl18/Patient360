# Patient360 Phase 9D — ₹0/Month Zero-Cost Demo Deployment Report

**Date:** 2026-12-16
**Project:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged)
**Mode:** Local configuration and code changes only. No commit, push, deployment, external account change, paid service, or real patient data.

---

## 1. Executive summary

Patient360 is now configured for a strictly zero-cost demonstration deployment on free tiers: **Render Free** (backend, no disk, ephemeral `/tmp` storage), **Neon Free** (PostgreSQL), **Qdrant Cloud Free** (vector database), **Vercel Hobby** (frontend), and the **Gemini free tier** (or the local mock/Ollama providers). No paid storage, hosting, or mandatory paid service was introduced, and Cloudflare R2 (or any usage-billed storage) was not configured.

The ephemeral-storage problem is handled honestly and safely:

1. Render Free is configured with `STORAGE_MODE=ephemeral` at `/tmp/patient360_documents`; the `/var/data` disk claim was removed from the blueprint and the docs that implied it was mandatory.
2. A small curated set of **synthetic demo PDFs is committed under `demo_data/documents`** (five one-page PDFs, ~1.2 KB each).
3. At startup on demo deployments, a new idempotent restoration service copies missing curated PDFs back into storage and re-synchronizes Qdrant from PostgreSQL chunks when the collection is empty. It never deletes, overwrites, or invents metadata.
4. The UI now states that uploaded PDFs are temporary on this free demo and that curated documents are restored automatically.
5. Readiness reports ephemeral storage as **writable but NOT durable** (never as persistent), and only when the deployment explicitly acknowledges the trade-off.

All five demo accounts, JWT/session revocation, patient isolation, research isolation, RAG/citations, and agent/HITL workflows are preserved. Verification: **329 tests collected, 325 passed, 4 skipped** (live-gated), Ruff and MyPy clean, frontend type-check/tests/build clean.

**Verdict: CONDITIONALLY READY for a zero-cost demo staging deployment** - the code and configuration are ready; the remaining conditions are external account setup steps (section 11) and the documented free-tier limitations (section 7).

---

## 2. Final zero-cost architecture

```
Browser
  └─ Vercel Hobby (React/Vite static build)
       └─ /api rewrite ──► Render Free web service (FastAPI, 1 worker)
                              ├─ Neon Free        PostgreSQL (metadata, chunks, users, jobs)
                              ├─ Qdrant Cloud Free vector index (derived from SQL chunks)
                              └─ /tmp/patient360_documents  ephemeral PDF storage
                                   ▲
                                   └─ startup restore from demo_data/documents (repository)
```

| Component | Free-tier choice | Cost | Durability |
| :--- | :--- | :--- | :--- |
| Backend hosting | Render Free web service, `--workers 1` | ₹0 | Ephemeral filesystem; service sleeps when idle |
| Frontend | Vercel Hobby | ₹0 | Static build (not in this repo's deployment files) |
| PostgreSQL | Neon Free | ₹0 | Managed, but quota-bound; treat as reconstructable demo data |
| Vector DB | Qdrant Cloud Free | ₹0 | Derived data; rebuildable from PostgreSQL |
| LLM | Gemini free tier (or mock/Ollama locally) | ₹0 | External quota |
| PDF storage | Render `/tmp` (ephemeral) | ₹0 | **Not durable**; curated PDFs restored from Git |
| Email/OTP | None (demo login only) | ₹0 | Not part of the product |

No paid disk, paid Render plan, paid storage bucket, or usage-billed service is required by this architecture.

---

## 3. Changes made

### Backend

| File | Change |
| :--- | :--- |
| `backend/core/config.py` | New `EPHEMERAL_STORAGE_ACKNOWLEDGED` setting (default `False`). |
| `backend/api/v1/health.py` | Production ephemeral storage is reported as writable but **NOT durable** when acknowledged, and DOWN otherwise. `/var/data` mount checks apply only in persistent mode. |
| `backend/demo/__init__.py`, `backend/demo/restore.py` | **New** restoration service and curated-document manifest: non-destructive binary restoration, Qdrant re-sync from SQL, operator CLI (`python -m backend.demo.restore [--force-vectors]`). |
| `backend/main.py` | Startup hook (only when `DEMO_ACCOUNTS_ENABLED`) runs the idempotent restoration; failures are logged and never block startup. |
| `scripts/seed_demo_data.py` | Prefers the curated PDFs; stores content-addressed **relative** storage paths (previously absolute paths that the storage adapter would reject on download); no longer leaves duplicate generated files. |

### Configuration and documentation

| File | Change |
| :--- | :--- |
| `.gitignore` | Added an exception so the curated `demo_data/documents/*.pdf` assets are versioned despite the global `*.pdf` ignore rule. |
| `render.yaml` | Removed the disk block; `STORAGE_MODE=ephemeral`, `STORAGE_LOCAL_PATH=/tmp/patient360_documents`, `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`; comments state that `/tmp` is not persistent and that `DEMO_ACCOUNTS_ENABLED` is for a synthetic public demo only. `plan: free` is unchanged. |
| `.env.example` | Documented `EPHEMERAL_STORAGE_ACKNOWLEDGED`. |
| `ARCHITECTURE.md`, `DEPLOYMENT.md` | Removed the claim that a `/var/data` disk is mandatory; describe the zero-cost ephemeral target, restoration, and the paid-disk option. |
| `demo_data/documents/*.pdf` | **New** curated synthetic PDFs (Eleanor echo, Eleanor consult, Marcus pathology, Clara nephrology, FLAURA trial). |

### Frontend

| File | Change |
| :--- | :--- |
| `frontend/src/features/documents/DocumentList.tsx` | Amber notice: uploads are temporary on this free demo, curated demo documents are restored automatically, all records synthetic. |
| `frontend/src/features/documents/DocumentUploadModal.tsx` | Upload notice: files may be lost on restart/redeploy; do not upload real patient information. |

### Tests

| File | Change |
| :--- | :--- |
| `tests/integration/test_phase9d_zero_cost_deployment.py` | **New** - 8 tests: curated PDFs exist and are valid; restore is idempotent; existing files are never overwritten; hash mismatch and legacy absolute paths are skipped; missing metadata is not invented; vectors re-sync only when empty or forced; acknowledged ephemeral storage is described as non-durable; the Render blueprint is zero-cost with no `/var/data` claim. |

No migration was added or executed against a real database; the schema is unchanged.

---

## 4. Demo document catalog and restoration design

`backend/demo/restore.py` defines the curated catalog:

| Repository PDF | Document title | Patient | Type |
| :--- | :--- | :--- | :--- |
| `eleanor_echo_2023.pdf` | Transthoracic Echocardiogram Report (2023) | SYNTH-10001 | lab_report |
| `eleanor_cardio_consult_2024.pdf` | Cardio-Oncology Consultation Note (2024) | SYNTH-10001 | patient_record |
| `marcus_molecular_pathology.pdf` | Comprehensive Molecular Pathology & NGS Report | SYNTH-10002 | lab_report |
| `clara_nephrology_consult.pdf` | Nephrology Consultation & Renal Function Assessment | SYNTH-10003 | patient_record |
| `flaura_trial_nejm_2018.pdf` | FLAURA: Osimertinib in Untreated EGFR-Mutated Advanced NSCLC | (research library) | research_paper |

All content is synthetic demonstration text and is explicitly labeled as such inside each PDF.

**Restoration algorithm (safe by construction):**

1. For each catalog entry, locate the Document row by exact title plus the synthetic patient MRN (or `patient_id IS NULL` for the research library). Soft-deleted rows are ignored.
2. If no row exists → count `missing_metadata`, create nothing.
3. If the stored `file_path` is not the content-addressed relative path of the curated PDF (legacy absolute path) → count `legacy_path`, skip.
4. If the stored SHA-256 differs from the curated PDF → count `hash_mismatch`, skip (never replaces possibly different data).
5. If the binary already exists → count `already_present`, never overwrite.
6. Otherwise write the curated bytes through the atomic storage adapter and verify the resulting path equals the stored metadata path.

No `DELETE`, no metadata `UPDATE`, no downgrade of the existing data. The summary counters are logged and returned.

The seeder now uses the same curated PDFs and writes relative content-addressed paths, so a fresh demo database is consistent with restoration.

---

## 5. Storage durability semantics and UI disclosure

- Render Free has no disk. `/tmp/patient360_documents` is emptied on restart/redeploy. The architecture never calls it persistent.
- `check_storage_health()` in production:
  - `STORAGE_MODE=ephemeral` without acknowledgement → **DOWN** (safe default).
  - `STORAGE_MODE=ephemeral` with `EPHEMERAL_STORAGE_ACKNOWLEDGED=true` → **UP** with the message "Ephemeral document storage is writable but NOT durable across restarts; user uploads may disappear and curated demo documents are restored at startup."
  - `STORAGE_MODE=persistent` → requires the `/var/data` mount (only possible with a paid disk; not configured).
- The UI tells users that uploads are temporary and that demo documents are restored; it also warns not to upload real patient information.

---

## 6. Metadata, ingestion, embeddings, and Qdrant reconstruction

| Data | Where it lives | If lost | Recovery |
| :--- | :--- | :--- | :--- |
| Demo PDF binaries | Render `/tmp` | On restart | Automatic from `demo_data/documents` (hash-matched, non-destructive) |
| Document metadata, chunks, citations data | Neon PostgreSQL | Only if the free DB expires/resets | Re-run `scripts/seed_demo_data.py` on the demo DB |
| Embeddings/vectors | Qdrant Cloud Free | Cluster expiry/inactivity | `resync_demo_vectors` re-embeds SQL chunks at startup when the collection is empty, or `python -m backend.demo.restore --force-vectors` |
| Ingestion status | PostgreSQL | With the DB | Re-seed |

Qdrant is treated as derived data: PostgreSQL chunks are authoritative, and the same FastEmbed model (`BAAI/bge-small-en-v1.5`, 384 dimensions, Cosine) regenerates identical vectors. Restoration only re-upserts; it never deletes points.

---

## 7. Free-tier quotas, expiry, and backup limitations

Exact quotas change frequently; the figures below are the **assumptions the architecture makes**, and the current limits must be confirmed in each provider dashboard during setup. Nothing here is a paid commitment.

| Service | What the demo assumes | Expiry / inactivity behavior | Backup limitation |
| :--- | :--- | :--- | :--- |
| Render Free | One web service, `--workers 1`, sleeps after inactivity, cold starts in about a minute | Instance-hour allowance resets monthly; service can be suspended when exhausted | No persistent disk; filesystem is lost on restart |
| Neon Free | Small project (< ~100 MB used), autosuspend when idle, pooled connection string with `sslmode=require` | Compute/storage caps; project can be suspended when over quota | Limited or no long-term PITR on free plans - verify; keep a manual `pg_dump` |
| Qdrant Cloud Free | One small cluster, collection `patient360_chunks` | Inactivity/quota policies may suspend or delete the cluster - verify | No long-term backups on free tier - vectors are rebuildable from PostgreSQL |
| Vercel Hobby | One static frontend project, non-commercial use | Bandwidth/build caps | Static assets are reproducible from Git |
| Gemini free tier | Low demo traffic | Rate limits / daily quotas | Not applicable |
| GitHub | Source, curated PDFs, migrations | None | The repository (plus the existing local bundle) is the offsite copy |

**Backup strategy for ₹0:** keep the synthetic demo database disposable and reconstructable. If any demo data must survive, take a manual `pg_dump` and copy `demo_data/documents` (already in Git); Qdrant never needs a backup because it can be rebuilt. Do not treat free-tier managed services as a backup.

**Restore verification:** after any reset, check `/api/v1/health/ready`, download one curated PDF and compare its SHA-256, run one RAG query, and confirm `python -m backend.demo.restore` reports `already_present` for all curated documents.

---

## 8. Security posture preserved

- **Five demo accounts** (Doctor, Nurse, Hospital Administrator, Patient, System Administrator) remain fixed-identity demo logins; no OTP, registration, or email provider is required.
- **JWT security:** HS256, access/refresh expiry, `jti`, shared `sid`, server-side revocation on logout, token-type enforcement.
- **Research isolation:** all `/research/*` routes enforce patient access (Phase 9C).
- **Patient isolation:** document, vector, RAG, timeline, agent, and job routes remain patient-scoped.
- **RAG/citations:** SQL revalidation, citation verification, abstention, clinical disclaimers.
- **Agent workflows:** LangGraph bounded loops, human-in-the-loop gate, write-scoped review.
- No security control was weakened to make the free deployment work; ephemeral storage is acknowledged, not disguised.

---

## 9. Verification results

| Check | Command | Exit | Result |
| :--- | :--- | :--- | :--- |
| Ruff | `python -m ruff check . --no-cache` | 0 | All checks passed |
| MyPy | `python -m mypy backend` | 0 | Success: no issues found in 102 source files |
| Backend suite | `python -m pytest tests -q` | 0 | **329 collected, 325 passed, 4 skipped** |
| New Phase 9D tests | `pytest tests/integration/test_phase9d_zero_cost_deployment.py` | 0 | **8 passed** |
| Frontend type-check | `npm run type-check` | 0 | 0 errors |
| Frontend tests | `npm test` | 0 | 8 files, 24 tests passed |
| Frontend build | `npm run build` | 0 | Success (JS 402.12 kB, gzip 92.44 kB; CSS 37.69 kB) |
| Alembic heads | `python -m alembic heads` | 0 | `3f7a9c1d2e40 (head)` (single head) |
| Alembic history | `python -m alembic history` | 0 | 5 linear revisions |

The 4 skips are the pre-existing opt-in live tests (`RUN_LIVE_INFRA_TESTS=1`); they are reported as SKIPPED, not passed.

---

## 10. Limitations and residual risks

1. **Ephemeral storage is inherently lossy.** User-uploaded PDFs disappear on restart/redeploy; only the curated demo PDFs are restored. This is disclosed in the UI and cannot be fixed without a paid disk or object storage (not approved).
2. **Demo identities are public.** Anyone can select any of the five personas, including administrative ones. The deployment must contain synthetic data only; irreversible patient deletion is disabled while `DEMO_ACCOUNTS_ENABLED` is true.
3. **In-process rate limiting and job executor.** One Render instance keeps limits effective; multiple replicas would dilute them and require a shared limiter/distributed queue.
4. **Restoration requires metadata to exist.** If Neon is reset, the seeder must be re-run; restoration deliberately does not invent documents. Legacy documents stored with absolute paths or different hashes are skipped with a warning (re-seed a fresh demo DB).
5. **Qdrant re-sync triggers when the collection is empty.** Partial vector loss can be repaired manually with `--force-vectors`.
6. **Free tiers can vanish.** Provider expiry/inactivity policies can reset PostgreSQL or Qdrant; the architecture is rebuildable but not durable.
7. **No deployed-environment verification.** Render/Vercel/Neon/Qdrant settings and quotas were not touched or verified (no external access in this phase).

---

## 11. Exact remaining setup steps (₹0/month)

1. **Neon (free):** create a project, copy the pooled PostgreSQL URL with `sslmode=require`, and keep it for Render only (never commit it).
2. **Qdrant Cloud (free):** create a cluster; create collection `patient360_chunks` with vector size **384**, distance **Cosine**; create keyword payload indexes for `patient_id` and `document_id`. (Production intentionally refuses to auto-create a missing collection.)
3. **Render (free):** create a Web Service from `render.yaml` (no disk). Set `DATABASE_URL`, `QDRANT_URL`, `QDRANT_API_KEY`, `CORS_ORIGINS` (the Vercel HTTPS origin), `GEMINI_API_KEY`, `SECRET_KEY` (generated), `DEMO_ACCOUNTS_ENABLED=true`, `STORAGE_MODE=ephemeral`, `STORAGE_LOCAL_PATH=/tmp/patient360_documents`, `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`. Optionally set `TRUSTED_PROXY_IPS` (Render proxy ranges are not stable; empty means one shared rate-limit bucket). The start command runs `alembic upgrade head`.
4. **Seed the synthetic demo data once** against the demo database with `python scripts/seed_demo_data.py` using a non-production `ENVIRONMENT` (the seeder refuses production). It creates the synthetic cohort, curated documents, chunks, studies and vectors. If Qdrant was unavailable, the next backend start re-syncs vectors from SQL.
5. **Vercel (Hobby):** import `frontend/` as the project (build `npm run build`, output `dist`). Either leave `VITE_API_URL` unset so the existing `/api` rewrites reach Render (update `frontend/vercel.json` if the Render hostname changes), or set `VITE_API_URL` to the Render origin and add that origin to the CSP `connect-src`.
6. **Verify:** `/api/v1/health/ready` (DB, Qdrant, storage, LLM, queue), all five demo logins, download of a curated PDF (SHA-256 match), and one grounded RAG query with citations.
7. **Operate:** treat the demo DB as disposable; reset/re-seed on demand; monitor free-tier quotas; never upload real patient data. If a quota is exceeded, the service degrades (DB/Qdrant DOWN in readiness) but nothing is silently lost from Git.
8. **Optional future step (requires approval, NOT done):** if durable uploads are ever needed, request approval for object storage (e.g. R2) or a paid Render disk.

---

## 12. Git safety confirmation

- Branch remains `main`; HEAD remains `1018b8c7827106aee2d9c8694e5989e7e75bf4f8`.
- No staged files, commits, pushes, deployments, or staging.
- All previous Phase 9A/9A.1/9A.2/9A.3/9B/9C modifications and untracked reports are preserved; no user change was discarded.
- New files in this phase: `demo_data/documents/*.pdf` (5), `backend/demo/__init__.py`, `backend/demo/restore.py`, `tests/integration/test_phase9d_zero_cost_deployment.py`, and this report.
- Modified files are listed in section 3. Final `git status --short` was captured after writing this report.

---

## Final verdict

**CONDITIONALLY READY** for a zero-cost demo staging deployment.

The ₹0/month architecture is configured and locally verified: Render Free with honest ephemeral storage, repository-curated synthetic PDFs with safe idempotent restoration, Qdrant reconstruction from PostgreSQL, and UI disclosure. Remaining conditions are external setup (Neon, Qdrant collection, Render environment variables, Vercel project, one-time synthetic seeding) and the inherent free-tier durability limits documented in section 7. This is a demonstration deployment, not a production patient-data system.
