# Deployment Verification Report

| Check | Result | Evidence / limitation |
|---|---|---|
| Vercel configuration | PASS (static review) | Root `vercel.json` builds `frontend/dist`, routes `/api/*` and `/health*` to the Render backend, and falls back to SPA entry point. |
| Render configuration | PASS (static review) | `render.yaml` binds Uvicorn to `0.0.0.0:$PORT`, uses `/health/ready`, provisions PostgreSQL, and specifies persistent document storage and Qdrant settings. |
| Production Vercel project(s) | BLOCKED | No provider account integration/credentials available to inspect project IDs, domains, duplicate deployments, build logs, or environment values. |
| Render live service | BLOCKED | No provider account integration/credentials available to inspect deployment logs or effective environment configuration. |
| Live frontend/backend smoke | NOT VERIFIED | Public endpoint fetch via available web tool failed; this is not evidence of application failure or success. |
| Google Cloud deployment | PASS | No deployment initiated; deployment-only repository assets removed. |
| Commit and branch push | PASS | Commit `8ba3ff4` is on `fix/patient360-production-deployment-cleanup`, based on fetched `origin/main`. |
| Pull request | BLOCKED | GitHub API returned HTTP 403 (`Resource not accessible by integration`); `gh` CLI is unavailable. The branch is pushed and ready for a PR. |
| Deployment | NOT TESTED | No deployment performed. |
| CI on pushed branch | NOT TESTED | No workflow run was returned for the pushed commit; current workflow triggers only `main`, `master`, and `phase-6-release-validation`, and PR creation was blocked. |

No secrets or production data were printed or modified.
