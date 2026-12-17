# Patient360 — Phase 18 Production Seed Execution Report

- **Timestamp:** 2026-12-17T14:19:47Z (19:49:47 IST)
- **Code Commit Deployed During Seed:** `6347c2a1765342b4983e19062cd2410b1c311a09` (identical app logic on `a979871`)
- **Authorization:** User explicitly approved seeding production Neon & Weaviate Cloud after dry-run verification.

## 1. Stage 1 Pre-Execution Verification
- Branch: `main` (`HEAD == origin/main` at `a979871f96103cf3924986a675d960905e7c3b41`, `0` modified tracked files).
- Live Render `/health/release`: `200`, `environment: "production"`, `git_commit_sha: "a979871f96103cf3924986a675d960905e7c3b41"`.
- Verified Neon target (redacted): `postgresql+psycopg2://ep-falling-meadow-bikfffjf-pooler.c-5.ap-southeast-1.aws.neon.tech/neondb` (`sslmode=require`, Alembic head `3f7a9c1d2e40`).
- Verified Weaviate target (redacted): `c423a4uspsrfcfn7xp5xijqw2x4.c0.eu-central-1.aws.weaviate.cloud`, collection `Patient360Chunks` (`384` dims, `vectors_count: 0`).
- Pre-seed Neon state: `users: 5` (the 5 demo personas only), `patients: 0`, `documents: 0`, `chunks: 0`, `events: 0`, `studies: 0`, `permissions: 0`.
- Caught prior to seed: setting `$env:ENVIRONMENT="production"` required process-local non-secret overrides `$env:DEBUG="false"`, `$env:CORS_ORIGINS="https://patient360-omega.vercel.app"`, `$env:STORAGE_MODE="ephemeral"`, `$env:STORAGE_LOCAL_PATH="/tmp/patient360_documents"`, `$env:EPHEMERAL_STORAGE_ACKNOWLEDGED="true"`, and a throwaway process-only `SECRET_KEY` (never written to `.env`, disk, or logs) because local `.env` contains dev defaults. First attempt without `STORAGE_LOCAL_PATH` failed cleanly at `Settings` import with zero writes.

## 2. Authorized Production Seed Command & Result
Executed in process-scoped PowerShell (`SEED_EXIT=0`, duration `29s`):
```powershell
.venv\Scripts\python.exe scripts\seed_demo_data.py --confirm-remote --confirm-production-demo
```
With process-only overrides: `ENVIRONMENT=production`, `DEBUG=false`, `DEMO_MODE=false`, `DEMO_ACCOUNTS_ENABLED=true`, `ALLOW_DEV_FALLBACKS=false`, `STORAGE_MODE=ephemeral`, `STORAGE_LOCAL_PATH=/tmp/patient360_documents`, `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`, `CORS_ORIGINS=https://patient360-omega.vercel.app`, and an ephemeral CSPRNG `SECRET_KEY`.

Observed outcome (`SEED_EXIT=0`):
- Validated Neon `neondb` and Weaviate `Patient360Chunks`.
- Embedded 7 patient chunks via `BAAI/bge-small-en-v1.5` (384 dims) and upserted all 7 vectors into `Patient360Chunks` (`HTTP 200 OK`).
- Excluded the 3 `research_paper` PDFs (`patient_id=None`) cleanly from Weaviate (zero warnings).
- Seeded 4 patients, 10 documents/chunks, 7 clinical events, and 3 landmark research trials cleanly.
