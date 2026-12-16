# Patient360 Single Production Architecture

**Audit date:** 2026-12-15
**Repository baseline:** `main` at `c5a9724` (PR #1 merged)
**Audit branch:** `codex/patient360-single-production`
**Audit PR:** [#2](https://github.com/Yanshuptl18/Patient360/pull/2), open against `main`

## Intended topology

```text
Browser → one canonical Vercel frontend → Render API
                                      ↘ existing managed PostgreSQL
                                      ↘ existing Qdrant
```

Google Cloud is excluded. There must be one official frontend URL, with Vercel previews for pull requests. Render is infrastructure for the same app; no separate durable worker is currently implemented.

## Verified provider state

| Component | Observed state | Result |
|---|---|---|
| Vercel `frontend` | Project ID `prj_AcWwOS9QQbHGdm6i2O2KjG1avVkz`; repo `Yanshuptl18/Patient360`; root project; production branch `main`; Ready on `c5a9724`; alias `https://frontend-roan-two-11.vercel.app` | Existing README URL; canonical candidate. `/health` currently falls through to the SPA. |
| Vercel `patient360` | Project ID `prj_WkzJxIVJkoBnxt1dLekr9sHkckvm`; same repo; root directory `frontend`; production branch `main`; Ready on `c5a9724`; alias `https://patient360-smoky.vercel.app` | Second production project and deployment. Its `/health` rewrite reaches Render. |
| Render backend | `patient360-backend`, Python 3, Oregon, Free, branch `main`; revision `9862725` remains live; deploy of `c5a9724` failed after 1m58s. Live start command still runs `scripts/seed_demo_data.py`. | **FAIL** for production readiness. The two Vercel aliases both still exist. |
| Database | Render’s detailed health endpoint reports SQLite connected | **FAIL** — production is not using the required managed PostgreSQL provider. |
| Vector database | Detailed health reports an embedded Qdrant substitute with 0 vectors; Render logs show Qdrant connection refused | **FAIL** — existing Qdrant is not connected. |
| Document storage | Health reports writable storage under `/opt/render/project/src/storage/documents` | **FAIL** — this is not verified durable storage. |
| LLM | Detailed health reports mock provider online | **FAIL** — production is serving mock responses. |
| Background jobs | In-process `ThreadPoolExecutor`; no separate durable worker or queue | **BLOCKED** for durable production processing. |

The latest live `GET /api/v1/health` response still reports SQLite, embedded Qdrant with 0 vectors, local storage at `/opt/render/project/src/storage/documents`, and mock LLM. The Render service health check remains `/health`; `/api/v1/health/ready` returns 404 until this branch is deployed. The Free plan explicitly does not support persistent disks. No PostgreSQL service was visible in the Render workspace, and no external provider, backup, version, schema, or records were verified. The inspected environment variable names do not include Qdrant URL/key, CORS origins, or Gemini API credentials; secret values were not viewed.

## Vercel consolidation decision

`frontend` is the documented URL and is the proposed canonical project. `patient360` is a duplicate production target: both projects are linked to the same repo, deploy `main`, and produce Ready preview builds for the same pull request. Each project has one Vercel-owned `vercel.app` production alias; no custom domain was listed. No project, deployment, Git integration, or domain was changed. A provider confirmation is still needed before removing the duplicate alias or pausing its production deployment automation.

## Fail-closed repairs in this branch

- Removed production demo seeding and unsafe SQLite/mock defaults from `render.yaml`.
- The Render blueprint now requires the existing PostgreSQL, Qdrant, CORS, LLM, and storage values to be supplied in Render; it does not invent secrets or create provider resources.
- Production settings reject demo mode, debug mode, SQLite, missing Qdrant credentials, local-only CORS, mock LLM, and storage outside `/var/data/`.
- Production database and Qdrant connection failures no longer silently fall back to ephemeral SQLite or in-memory vectors; production startup also refuses automatic schema creation and missing Qdrant collection creation.
- Detailed readiness returns HTTP 503 when dependencies are degraded or unavailable. The branch's Render blueprint health check targets `/api/v1/health/ready`; the live Render setting remains `/health` until deployment.
- A dependency-independent `/api/v1/health/live` endpoint and a storage interface have been added. The storage interface still wraps only local filesystem storage; it does not itself make files durable.

These changes have not been deployed. The current Render environment still reports unsafe live configuration, and the required provider values and durable storage are not available or confirmed.

## Release blockers

1. Identify and configure the existing PostgreSQL URL and Qdrant URL/key in Render without exposing values.
2. Choose and configure an available durable document storage provider. Render confirms persistent disks are not supported on the current Free plan; no paid upgrade or other provider was selected.
3. Select and configure a real supported LLM provider and secret.
4. Configure CORS with the approved Vercel production origin.
5. Confirm the canonical Vercel project and approve the disposition of `patient360-smoky.vercel.app` before changing its domain or deployment automation.
6. Reconcile the current Render variables before deploying; the new startup guards intentionally refuse the present unsafe configuration.
7. Verify live auth, upload/OCR, ingestion, retrieval, citations, persistence, and the full frontend API flow with synthetic data after the dependencies are ready.

No provider configuration, production data, domain, database, or Qdrant collection was changed during this audit. The two Vercel projects and aliases remain active, so there is not yet one account-level production frontend URL.
