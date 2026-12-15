# Production Smoke Test Report

**Date:** 2026-12-15  
**Overall:** **BLOCKED** — production endpoints could not be reached by available inspection tools and provider credentials were unavailable. No synthetic account or document was created in production.

## Endpoint checks

| Target | Result | Evidence |
|---|---|---|
| Frontend `https://frontend-roan-two-11.vercel.app` | **BLOCKED** | Public web fetch returned inaccessible; official domain not independently verified. |
| Render API `https://patient360-backend.onrender.com/health/ready` | **BLOCKED** | Public web fetch returned inaccessible; Render CLI failed DNS and had previously reported expired token. |
| Frontend API rewrite / CORS | **NOT TESTED** | Requires live frontend and backend access. |

## Production workflows

Registration/login/logout, invalid credentials, expired JWT, protected routes, user isolation, PDF upload, OCR, text extraction, ingestion-job polling, dense/BM25/hybrid/RRF retrieval, RAG answers and citations, and persistence were **NOT TESTED in production**. No performance measurements are reported.

Local automated coverage did pass: backend tests exercise auth, document validation/isolation, ingestion, retrieval, RAG, citations and token expiration using isolated test fixtures. Those results do not establish production provider connectivity or behavior; see `TEST_RESULTS.md`.

## Safety

Only repository-provided synthetic test fixtures were used locally. No real patient data, production records, database tables, or Qdrant collections were accessed or modified. Production acceptance remains blocked pending provider access and a synthetic test account approved for that environment.
