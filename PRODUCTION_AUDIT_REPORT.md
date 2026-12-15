# Production Audit Report

## Approved deployment topology

| Component | Target | Status |
|---|---|---|
| Frontend | Vercel | CONFIGURED LOCALLY; account project mapping BLOCKED |
| Backend and worker | Render | Blueprint reviewed; live service configuration BLOCKED |
| Relational data | Existing managed PostgreSQL provider | Provider and live connectivity BLOCKED |
| Vector data | Existing configured Qdrant provider | Configuration reviewed; live connectivity BLOCKED |
| Google Cloud | PASS | Removed from active deployment assets; no deployment performed |

## Repository findings

- The active Vercel configuration builds the Vite frontend and rewrites API and health requests to `https://patient360-backend.onrender.com`.
- `render.yaml` configures Render web and worker services, PostgreSQL, persistent document storage, Qdrant, and production environment flags. Actual account values and service state are not visible from this checkout.
- Removed the Cloud Run deploy scripts, Cloud Build deployment configs, Cloud Run live verifier, and `.gcloudignore` after confirming they were deployment-specific.
- Removed the unused GCP Secret Manager branch from `backend.core.secrets`; environment-based secret lookup remains.
- No Vercel or Render integration credentials were available in the repository tools. Provider project IDs, deployment logs, environment variable presence, and live service behavior remain BLOCKED.
- Production patient isolation and account-level access controls were not re-tested against live accounts in this pass. No production data was changed.

## Remaining risks and limitations

- Production health endpoint and Vercel site could not be fetched with the available web tool. This is NOT VERIFIED, not a pass.
- Integration work is isolated on `fix/patient360-production-deployment-cleanup`, created from fetched `origin/main` and pushed. GitHub's connected integration rejected PR creation with HTTP 403; no deployment was performed.
- Vercel has one local project configuration. Whether multiple Vercel projects exist and which should serve production requires provider account access.
