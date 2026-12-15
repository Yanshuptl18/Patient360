# Render Production Audit

**Date:** 2026-12-15  
**Intended API URL:** `https://patient360-backend.onrender.com`  
**Live provider audit:** **BLOCKED** — Render CLI could not reach `api.render.com` because DNS lookup failed; a prior CLI attempt in this session also reported an expired token. No live service settings or secrets were retrieved.

## Checked-in `render.yaml` review

| Area | Repository setting | Result |
|---|---|---|
| Service | One Python web service named `patient360-backend`, Oregon, free plan | Static config only; actual service, repository, and plan unknown. |
| Branch | `main` | Configured in blueprint; live branch unknown. |
| Build | `pip install -r requirements.txt` | Plausible, dependency install not executed as Render. |
| Start | Seeds demo data, then runs Uvicorn on `0.0.0.0:$PORT`, one worker | Port binding is correct; seeding demo data in production is unsafe. |
| Health | No `healthCheckPath` in current `render.yaml` | **FAIL (repository config)**; blueprint does not define the documented readiness check. |
| Environment | `ENVIRONMENT=production`, `DEBUG=false`, `DEMO_MODE=true` | **FAIL (repository config)** — demo mode enabled. |
| Database | `DATABASE_URL=sqlite:///./patient360.db` | **FAIL (repository config)** — not PostgreSQL and not durable on ephemeral disk. |
| LLM | `LLM_PROVIDER=mock`, `ALLOW_MOCK_IN_PRODUCTION=true` | **FAIL (repository config)** — mock provider explicitly allowed in production. |
| Qdrant | No `QDRANT_URL`, `QDRANT_API_KEY`, or collection configured | **FAIL (repository config)** — existing external Qdrant is not wired by this blueprint. |
| Persistent documents | `STORAGE_LOCAL_PATH=./storage/documents`, no persistent disk/object store | **FAIL (repository config)** — durable storage not configured. |
| Worker | No separate worker service | Current code uses an in-process `ThreadPoolExecutor`, which is not a durable background queue across restarts. |
| CORS/secrets | Blueprint does not specify `CORS_ORIGINS`, JWT secret, or provider secrets | **NOT CONFIGURED in blueprint**; live environment unknown. |

The application defaults `CORS_ORIGINS` to localhost values. If the frontend reaches Render directly rather than through same-origin Vercel rewrites, production origins must be explicitly configured. Live CORS behavior is not verified.

These findings describe the repository blueprint, not necessarily the currently running Render service. Do not sync or deploy the blueprint until it is reconciled against the live account and service secrets. An incorrect push could disrupt service.

## Live checks

- Actual service ID, repository, root, runtime version, build/start overrides, environment, deployment status, duplicate services, and worker state: **BLOCKED**.
- Public `/health/ready` fetch: **NOT TESTED successfully**; the web fetch tool could not access the URL.
- PostgreSQL connectivity/migrations/indexes: **NOT TESTED against production**.
- Qdrant connectivity, auth, collection and dimensions: **NOT TESTED against production**.
- Production worker processing, persistent storage, and cold-start/latency measurements: **NOT TESTED**.
- No provider configuration or production data was changed.
