# Vercel Project Audit

**Date:** 2026-12-15
**Account:** `yanshupatel453-5379`
**Repository:** `Yanshuptl18/Patient360`

## Project inventory

| Project | Project ID | Root | Build settings | Production branch | Production alias / state |
|---|---|---|---|---|---|
| `frontend` | `prj_AcWwOS9QQbHGdm6i2O2KjG1avVkz` | `/` (repository root) | Vite; build command `npm run build`; output `dist`; install command inherited | `main` | `frontend-roan-two-11.vercel.app`; Ready from `c5a9724` |
| `patient360` | `prj_WkzJxIVJkoBnxt1dLekr9sHkckvm` | `frontend/` | Nested `frontend/vercel.json`: `npm run build`, output `dist` | `main` | `patient360-smoky.vercel.app`; Ready from `c5a9724` |

Both projects are connected to the same GitHub repository. Their production aliases are Vercel-owned `vercel.app` domains; the domain settings showed no custom domain. The projects are duplicates for production purposes. Both also emitted Ready preview deployments and Vercel statuses for PR #2, explaining duplicate Vercel checks.

## Canonical project

`frontend` is the proposed canonical project because its alias is the URL already documented by the repository and it serves the current Patient360 app. Its official URL remains `https://frontend-roan-two-11.vercel.app` pending the final account-level production handoff. The second project is not deleted, its alias is not removed, and its production automation is not changed in this audit because the `patient360-smoky.vercel.app` alias may still be used.

## Environment variables and behavior

- Both project settings pages reported **no project environment variables**. No secret values were accessed.
- The `frontend` production alias loads the Patient360 interface and displays a **DEMO MODE** badge. Its currently deployed `/health` path falls through to the SPA; `/api/health` reaches the backend and returns JSON `{"detail":"Not Found"}` because that backend path does not exist.
- The `patient360` alias’s `/health` rewrite returns the backend liveness response `{"status":"OK","version":"0.1.0"}`.
- Both projects build previews for a PR branch. Vercel posted Ready statuses for both projects on PR #2.

## Repository configuration

The repository has two checked-in Vercel configurations:

| File | Intended root | Behavior |
|---|---|---|
| [`vercel.json`](vercel.json) | Repository root | Builds the Vite app from `frontend/`, rewrites `/api/*`, `/health`, `/docs`, and `/openapi.json` to Render, then falls back to `index.html`. |
| [`frontend/vercel.json`](frontend/vercel.json) | `frontend/` | Builds the app from the frontend root and rewrites `/api`, `/health`, `/docs`, and `/openapi.json` to Render before the SPA fallback. Docs/OpenAPI shortcuts target `/api/v1/docs` and `/api/v1/openapi.json`. |

Both configs target `https://patient360-backend.onrender.com`. The different `/health` behavior is verified live and should be reconciled if the root project remains canonical.

## Required provider handoff

- Keep `frontend` as the only official project/URL and production branch `main`.
- Keep `patient360` intact until its existing alias is no longer needed. Before changing its production branch or removing its alias, confirm that no user or external link depends on it.
- Preserve the existing preview behavior for pull requests.
- No domains, project settings, Git integrations, or deployment triggers changed. The root rewrite repair is only in the audit branch and has not reached the live alias.
