# Patient360 — Phase 18 Render PDF Restoration Report

- **Timestamp:** 2026-12-17T14:22:46Z (initial restart) / re-verified `2026-12-17T14:30:55Z` (`e006b01`)
- **Service:** `Patient360` (`srv-dchomn9ksfps739v1io0`, Render Free)
- **URL:** `https://patient360-0uy1.onrender.com`

## 1. Controlled Restart & Redeploy Observations

1. **Stage 4 Controlled Restart (`dep-dchurr7f3r2c73ba6ubg` on commit `a979871`):**
   - Triggered `Manual Deploy -> Restart service` in Render Dashboard with zero env-var/secret/infrastructure modifications.
   - Startup log `[mlqbw]` confirmed:
     ```text
     backend.main:72 - Demo asset restoration summary: {'restored': 10, 'already_present': 0, 'missing_metadata': 0, 'hash_mismatch': 0, 'legacy_path': 0, 'storage_error': 0, 'vectors_upserted': 0}
     ```
2. **Subsequent Live Deployment After `gemini-3.5-flash-lite` Migration (`dep-dchv2v4nq2es73b3j7e0` on commit `e006b01`):**
   - Startup log `[m9t2s]` (`14:30:40Z`) again confirmed full ephemeral restoration after container replacement:
     ```text
     backend.main:72 - Demo asset restoration summary: {'restored': 10, 'already_present': 0, 'missing_metadata': 0, 'hash_mismatch': 0, 'legacy_path': 0, 'storage_error': 0, 'vectors_upserted': 0}
     ```

## 2. Live API Verification of Restored Storage & Readiness

- `GET /health/release` -> `200`, `git_commit_sha: "e006b0106ec542b28a109b7fad13fb4c587d5204"`, `environment: "production"`, `storage_mode: "ephemeral"`, `llm_model: "gemini-3.5-flash-lite"`.
- `GET /api/v1/health/ready` -> **`200 HEALTHY`** (`database: UP`, `vector_store: UP (7 vectors)`, `storage: UP`, `llm_provider: UP (Gemini gemini-3.5-flash-lite online)`, `ingestion_queue: UP`).
- `GET /api/v1/documents/{id}/download` for seeded Eleanor Vance (`SYNTH-10001`) document -> **`200 OK`**, valid binary `%PDF-` header confirmed (`1186` bytes on first seeded doc / `905` bytes on Cardio-Oncology note).
- Ephemeral storage limitation: User-uploaded PDFs reside in `/tmp/patient360_documents` and remain non-durable across Render restarts, while the 10 curated `demo_data/documents/*.pdf` binaries automatically re-populate on every startup.
