# Production Smoke Test Report

**Date:** 2026-12-15
**Overall:** **FAIL / BLOCKED** — frontend loads, but the live backend is using demo and ephemeral substitutes rather than the required production providers.

## Read-only endpoint checks

| Target | Result | Evidence |
|---|---|---|
| `https://frontend-roan-two-11.vercel.app` | **PASS (page load only)** | Patient360 app loads and visibly displays **DEMO MODE**. The app is not verified as production-safe. |
| `https://patient360-smoky.vercel.app` | **PASS (page load only)** | Second production alias also serves the app. |
| `https://patient360-backend.onrender.com/health` | **PASS (liveness only)** | Returns `status: OK`. |
| `https://patient360-backend.onrender.com/api/v1/health/ready` | **FAIL** | Returns `404 Not Found`; the readiness implementation in this branch has not been deployed. |
| `https://patient360-backend.onrender.com/api/v1/health/live` | **NOT DEPLOYED** | New dependency-independent liveness route exists in this branch only. |
| Render `/api/v1/health` | **FAIL (false positive)** | HTTP response reports `HEALTHY`, while the component details show SQLite, embedded Qdrant with 0 vectors, local non-durable storage, and mock LLM. |
| `frontend-roan-two-11.vercel.app/health` | **FAIL** | SPA fallback is served instead of the backend liveness route. |
| `patient360-smoky.vercel.app/health` | **PASS** | Nested Vercel config rewrites this route to Render and returns `status: OK`. |
| Vercel PR previews | **PASS** | Vercel bot reported Ready previews for both `frontend` and `patient360` on PR #2. |

Render logs report Qdrant connection refused and fallback to an embedded in-memory vector store. The live detailed health message identifies the database as SQLite and the LLM as mock. No actual PostgreSQL/Qdrant connectivity was established.

The latest direct read of `/api/v1/health` on 2026-12-15 again reported SQLite, embedded Qdrant with 0 vectors, storage under `/opt/render/project/src/storage/documents`, and a mock LLM. The reported `HEALTHY` status is a false positive for production readiness. Render's configured start command still runs `scripts/seed_demo_data.py`; this is a live release blocker. The live service still uses revision `9862725`; the later `c5a9724` deployment failed. No production writes were performed.

## Workflows not run against production

Registration/login/logout, auth and patient isolation, document upload, OCR, ingestion status, dense/BM25/hybrid/RRF retrieval, RAG citations, and persistent storage were **NOT TESTED** against production. The live service is demo-mode and its storage/database/vector configuration is unsafe, so no account or document was created. No real patient data was accessed.

Local suites cover auth, token expiry, access isolation, document processing, retrieval, RAG, citations, OCR, and security using synthetic fixtures. They do not prove production provider connectivity; see [TEST_RESULTS.md](TEST_RESULTS.md).
