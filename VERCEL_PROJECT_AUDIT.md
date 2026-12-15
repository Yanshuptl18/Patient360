# Vercel Project Audit

**Date:** 2026-12-15  
**Status:** **BLOCKED** for account-level audit; repository configuration reviewed.

## Evidence available

The checkout contains two Vercel configs:

| Config | Implied project root | Build | Output | API destination | SPA behavior |
|---|---|---|---|---|---|
| [`vercel.json`](vercel.json) | Repository root | `cd frontend && npm install && npm run build` | `frontend/dist` | `https://patient360-backend.onrender.com/api/$1` | `/(.*)` → `/index.html` |
| [`frontend/vercel.json`](frontend/vercel.json) | `frontend/` | `npm run build` | `dist` | Same Render host, with explicit `/api`, `/health`, `/docs`, and `/openapi.json` rewrites | `/(.*)` → `/index.html` |

Both configurations point to the same application and backend. The repository root configuration is compatible with a root-based `patient360` project; the nested configuration is compatible with a `frontend`-root project. These local files do not prove which projects exist or which is canonical.

## Project inventory

The user has observed Vercel statuses named `frontend` and `patient360`. Current account authentication/tools did not expose Vercel project settings. As a result, the following fields are all **NOT VERIFIED** for both projects: project ID, Git repository, production branch, root directory, framework, build/install/output overrides, environment variable names, domains, deployment history/status, Git integration, auto-deploy behavior, and preview domains.

| Decision | Result |
|---|---|
| Canonical project | **NOT DETERMINED** |
| Duplicate or obsolete project | **NOT DETERMINED**; do not disable or delete either project without domain/deployment inspection. |
| Official production URL | README documents `https://frontend-roan-two-11.vercel.app`; **not verified** as the official/current production domain. |
| Active production deployments | **UNKNOWN** |
| Preview deployments | **UNKNOWN** |
| Production branch | Intended `main`; live setting **UNKNOWN** |
| Vercel account CLI/integration | No Vercel CLI or Vercel provider connector available in this session. |

## Static checks and risks

- Both configs reference `https://patient360-backend.onrender.com` and route the SPA fallback.
- Frontend calls default to same-origin relative paths (`VITE_API_URL` defaults to an empty string); app code does not contain a production localhost fallback. This is consistent with using Vercel rewrites, but the live rewrite has not been exercised.
- No frontend credential is defined in the checked-in Vite config. Actual Vercel environment variable names and the built production artifact remain unavailable for inspection.
- The two configurations overlap and could support two independently connected Vercel projects. This is a credible explanation for two status checks, but it is not enough to prove duplicate production deployments.
- The root config explicitly rewrites `/api/*` but not `/health`, `/docs`, or `/openapi.json`; the nested config includes those routes. `README.md` currently presents docs/health through the Vercel host, so project root selection affects those URLs.
- No production environment variable names/values, build logs, deployment artifacts, domain assignments, or API behavior were visible. No secret values were accessed.
- Public fetch of the documented frontend URL was inaccessible via the available web fetch tool; availability is **NOT VERIFIED**, not a failure conclusion.

## Safe next step

Inspect both Vercel projects in the account, including domain assignments and latest production and preview deployments. Choose one whose Git integration, root, rewrites, and official domain match the app. Keep the other intact until its dependencies are known; if redundant, disable production automation while preserving previews as appropriate. No Vercel project or domain was changed in this audit.
