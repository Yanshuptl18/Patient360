# Patient360 — Phase 18 Baseline Report

- **Timestamp:** 2026-12-17T14:11:55Z (19:41:55 IST)
- **Initial Phase 18 Git SHA:** `26b47cd4b85234bc65aa5008c9bc4b5211eeda80` (`main` == `origin/main`, 0 tracked edits, 36 untracked `PHASE_*` / `PATIENT360_*` report files preserved)
- **Verified Code-Fix Commit Pushed in Phase 18:** `6347c2a1765342b4983e19062cd2410b1c311a09` (`main` == `origin/main`)

## Phase 1 Baseline Commands & Outputs

- `git branch --show-current`: `main`
- `alembic heads`: `3f7a9c1d2e40 (head)` (linear 5-revision chain: `d676e66d42c9` -> `c9d29162d685` -> `81482697eea8` -> `9a1b2c3d4e5f` -> `3f7a9c1d2e40`)
- Initial live probe (`2026-12-17T13:57:18Z`) hit transient local DNS error `[Errno 11001] getaddrinfo failed`; immediate DNS + HTTP re-probe (`13:58:16Z`) succeeded and revealed that Render `/api/v1/health/ready` had transitioned from Phase 17 `503 DEGRADED` to **`200 HEALTHY`** (`llm_provider: UP Gemini (gemini-2.5-flash-lite) online`).
- Inspected `.env` sanitized targets (no credentials exposed): local `DATABASE_URL` points to remote Neon PostgreSQL host `ep-falling-meadow-bikfffjf-pooler.c-5.ap-southeast-1.aws.neon.tech/neondb`, while `ENVIRONMENT=development` and `WEAVIATE_COLLECTION_NAME=Patient360Chunks`.

## Baseline Results Summary

| Category | Status | Details |
| --- | --- | --- |
| Live Render (`6347c2a`) | **VERIFIED** | `/` `200`, `/health` `200`, `/health/release` `200`, `/api/v1/health` `200`, `/api/v1/health/ready` `200 HEALTHY`, `/api/v1/auth/demo-roles` `200` |
| Live Vercel (`0f85462`) | **VERIFIED** | `https://patient360-omega.vercel.app/` `200`, `OPERATIONAL` UI banner, 0 console/CORS errors |
| Live Neon Demo Data | **PENDING USER APPROVAL** | Neon holds schema + user accounts (`0` synthetic patients/documents, `0` vectors in Weaviate `Patient360Chunks`) |
| Remaining Action Needed | **USER APPROVAL** | Explicit user authorization to run `scripts/seed_demo_data.py` with `--confirm-remote --confirm-production-demo` (or against production Neon + Weaviate) |
