# Patient360 Single Production Architecture

**Audit date:** 2026-12-15  
**Repository baseline:** `main` at `c5a972433905113bd339bbe3002a27cc009b2c82` (PR #1 merged)  
**Current work branch:** `codex/patient360-single-production`

## Intended topology

```text
Browser → one canonical Vercel frontend → Render API
                                     ↘ existing PostgreSQL
                                     ↘ existing Qdrant
```

This is one Patient360 application made from separate infrastructure services. Google Cloud is excluded from the deployment architecture.

| Component | Intended target | Audit status |
|---|---|---|
| Frontend | One Vercel project, production branch `main` | **BLOCKED** — project settings/domains cannot be inspected with current account access. |
| Frontend URL | `https://frontend-roan-two-11.vercel.app` is the URL currently documented in README | **BLOCKED** — public fetch failed and official domain ownership is not verified. |
| Backend | Render, documented URL `https://patient360-backend.onrender.com` | **BLOCKED** — Render account unavailable; public health fetch failed. |
| Database | Existing managed PostgreSQL provider | **BLOCKED** — no production connection test. Current Render blueprint sets SQLite. |
| Vector DB | Existing Qdrant provider | **BLOCKED** — no production connection test. Current Render blueprint does not configure Qdrant. |
| Document storage | Durable managed/object storage | **FAIL (repository config)** — app uses local filesystem and Render blueprint does not configure durable storage. |

## Deployment count and branch

- Canonical Vercel project: **NOT DETERMINED**.
- Candidate projects: `frontend` (seen as a Vercel check) and `patient360` (seen as a Vercel check); project IDs, roots, domains, environments, and deployment records were not available. Both checked-in `vercel.json` files build the same Vite app, so duplicate projects are plausible, not proven.
- Official production frontend URLs: **0 verified**. One URL is documented as a live demo but could not be confirmed.
- Active production frontend deployments: **UNKNOWN**.
- Preview deployments: **UNKNOWN**. Vercel checks alone do not establish production deployment count.
- Intended production branch: `main`; actual Vercel production branch is **UNKNOWN**.
- Render API and any worker count: **UNKNOWN** in the provider account. The current code dispatches ingestion with an in-process thread pool and does not define a separate durable worker/queue.

## Required reconciliation before release

1. Inspect both Vercel projects, their domains and production/preview deployments, then designate one canonical project on `main`. Preserve useful previews and domains until dependencies are known.
2. Inspect Render's live service before changing its blueprint. The checked-in blueprint currently seeds demo data, enables demo mode, uses SQLite and a mock LLM, and omits Qdrant and persistent storage. Do not deploy these settings as production.
3. Configure the existing PostgreSQL, Qdrant, secure production secrets, CORS, and durable document storage without inventing provider values.
4. Verify provider health, frontend rewrites, authentication, upload/OCR, ingestion, retrieval and citations with synthetic data.

No provider configuration, domain, database, Qdrant collection, or production data was modified during this audit.
