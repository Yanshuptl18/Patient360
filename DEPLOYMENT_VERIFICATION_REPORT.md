# Deployment Verification Report

Updated 2026-12-15. This report describes the current merged `main` baseline and does not claim a production deployment.

| Check | Result | Evidence / limit |
|---|---|---|
| PR #1 merged into `main` | **PASS** | GitHub PR state is closed/merged; merge commit `c5a972433905113bd3397158fd06881c1d3cdb29`. |
| Local root Vercel config | **PASS (static only)** | Builds `frontend/dist` and routes API calls to documented Render host. Live project ownership and routing are unknown. |
| Canonical Vercel project/domain | **BLOCKED** | No account-level project/domain/deployment evidence available. |
| Checked-in Render blueprint | **FAIL** | Demo seeding/demo mode, SQLite, mock LLM, and no explicit health check, Qdrant credentials, or persistent storage. |
| Live Render service/settings | **BLOCKED** | Render CLI DNS failure (`api.render.com`); earlier attempt reported expired token. |
| PostgreSQL/Qdrant | **BLOCKED** | No live connectivity test or provider configuration. |
| Frontend/backend public smoke | **BLOCKED** | Public fetch tool could not access the documented URLs. |
| Local tests | **PASS** | See `TEST_RESULTS.md`; pytest required execution outside the Windows sandbox. |
| Production deployment | **NOT DEPLOYED** | No deployment was initiated. |
| Google Cloud deployment | **PASS (excluded)** | No Google Cloud deployment target or deployment action used. |
