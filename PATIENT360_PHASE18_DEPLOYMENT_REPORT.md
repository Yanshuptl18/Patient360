# Patient360 — Phase 18 Deployment Report

- **Timestamp:** 2026-12-17T14:11:55Z (19:41:55 IST)
- **Git Code Commit Deployed on Render:** `6347c2a1765342b4983e19062cd2410b1c311a09`
- **Frontend Served on Vercel:** `https://patient360-omega.vercel.app/` (bundle `/assets/index-Dtk-whW5.js`)

## Live Production Telemetry Verified at `2026-12-17T14:11:53Z`

| Endpoint | HTTP | Latency | Live Output Evidence |
| --- | --- | --- | --- |
| `https://patient360-0uy1.onrender.com/` | `200` | `845.2ms` | `environment: "production"`, `ACAO: https://patient360-omega.vercel.app` |
| `https://patient360-0uy1.onrender.com/health` | `200` | `642.8ms` | `{"status": "OK", "version": "0.1.0"}` |
| `https://patient360-0uy1.onrender.com/health/release` | `200` | `652.1ms` | `git_commit_sha: "6347c2a1765342b4983e19062cd2410b1c311a09"`, `environment: "production"`, `database_backend: "postgresql"`, `storage_mode: "ephemeral"`, `llm_provider: "gemini"`, `llm_model: "gemini-2.5-flash-lite"`, `ocr_tesseract_available: false` |
| `https://patient360-0uy1.onrender.com/api/v1/health` | `200` | `3440.4ms` | `status: "HEALTHY"`, all 5 components `UP` |
| `https://patient360-0uy1.onrender.com/api/v1/health/ready` | `200` | `2354.8ms` | `database: UP (695ms)`, `vector_store: UP (146ms, 0 vectors)`, `storage: UP (0ms)`, `llm_provider: UP (212ms, Gemini (gemini-2.5-flash-lite) online)`, `ingestion_queue: UP (703ms)` |
| `https://patient360-0uy1.onrender.com/api/v1/auth/demo-roles` | `200` | `601.6ms` | `demo_mode: true`, all 5 demo personas returned |
| `https://patient360-omega.vercel.app/` | `200` | `766.8ms` | Serves Weaviate UI, Chrome confirmed `OPERATIONAL` status, `0` console errors, `0` CORS errors, Doctor login `200` + logout `200` |

## Runtime & Operational Status

- **Cost Tier:** Strictly ₹0/month free-tier infrastructure (Render Free, Neon Free, Weaviate Cloud Free, Vercel Hobby, Gemini free tier `gemini-2.5-flash-lite`).
- **Ephemeral Storage Behavior:** Render Free has no disk (`storage_mode: "ephemeral"`). Uploaded user PDFs are temporary across container restarts; bundled synthetic PDFs under `demo_data/documents/` auto-restore at startup once SQL `Document` metadata is seeded in Neon.
- **Tesseract OCR:** Not available (`ocr_tesseract_available: false`); scanned image-only PDFs return safe empty text with `requires_human_verification=True` (no fabricated text/confidence).
- **Remaining Gap:** Live Neon has `0` seeded synthetic patients/documents and Weaviate `Patient360Chunks` has `0 vectors` pending explicit user authorization for Phase 3/7 synthetic data seeding.
