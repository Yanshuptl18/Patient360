# Deployment Verification Report

**Updated:** 2026-12-15

| Check | Result | Evidence / limit |
|---|---|---|
| PR #1 merged | **PASS** | Merge commit `c5a972433905113bd3397158fd06881c1d3cdb29`. |
| Vercel project inventory | **PASS** | Two projects (`frontend`, `patient360`) connected to the same repository; both production aliases point to Ready deployments from `main`. |
| Canonical Vercel URL | **PASS (documented candidate)** | `https://frontend-roan-two-11.vercel.app` remains the repository-documented URL. The second production alias remains active pending approval to change its domain/automation. |
| Vercel previews | **PASS** | Both project statuses reported Ready previews for PR #2. |
| Render liveness | **PASS** | `/health` returns `status: OK`. |
| Render readiness | **FAIL** | `/health/ready` returns 404; `/api/v1/health` returns HTTP success with unsafe SQLite, embedded Qdrant, local storage, and mock LLM details. |
| PostgreSQL | **FAIL** | Live detailed health reports SQLite. |
| Qdrant | **FAIL** | Live detailed health reports embedded store with 0 vectors; Render logs show Qdrant connection refused. |
| Durable storage | **FAIL** | Local path is under Render’s source/build directory; no persistent disk configured. |
| Render deploy | **FAIL** | Latest deploy of `c5a9724` exited 1; previous revision remains live. |
| Current branch local tests | **PASS** | See `TEST_RESULTS.md`; CI must be rechecked after repair commit push. |
| Production application workflows | **NOT TESTED** | No real or synthetic accounts/documents created due unsafe live service state. |
| Google Cloud | **PASS (excluded)** | No Google Cloud deployment target or action used. |
| Provider changes | **NOT PERFORMED** | No secrets, domains, plans, database, Qdrant, or deployment settings changed. |
