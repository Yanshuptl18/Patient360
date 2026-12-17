# Patient360 — Production Environment Variables Reference

**Note:** Never commit real secret values to Git. Configure secrets directly in the Render and Vercel dashboards.

---

## 1. Render Backend Service (`render.yaml`)

| Variable | Required | Value / Format | Notes |
| :--- | :--- | :--- | :--- |
| `ENVIRONMENT` | Yes | `production` | Activates strict `validate_production_safety()` checks. |
| `DEBUG` | Yes | `false` | Must be `false` in production. |
| `DEMO_MODE` | Yes | `false` | Must be `false` in production (disables legacy demo seeding/OTP shortcuts). |
| `DEMO_ACCOUNTS_ENABLED` | Yes | `true` | Explicit opt-in enabling the 5 synthetic demo accounts on the public portfolio demo. |
| `EXPOSE_DEV_OTP` | No | `false` | Must be `false` (default); rejected if `true` in production. |
| `ALLOW_DEV_FALLBACKS` | No | `false` | Must be `false` (default); rejected if `true` in production. |
| `SECRET_KEY` | Yes | >= 32 random hex/URL-safe chars | Generated via Render (`generateValue: true`) or `openssl rand -hex 32`. |
| `JWT_SECRET_KEY` | Optional | >= 32 random chars | If set, overrides `SECRET_KEY` for JWT signing & verification. |
| `METRICS_AUTH_TOKEN` | Yes | >= 32 random chars | Guards `/metrics` via `X-Metrics-Token` header. |
| `DATABASE_URL` | Yes | `postgresql+psycopg2://<user>:<pass>@<neon-host>/<db>?sslmode=require` | Neon managed PostgreSQL connection string (SSL required). |
| `WEAVIATE_URL` | Yes | `https://<cluster-id>.weaviate.cloud` | Weaviate Cloud cluster URL. |
| `WEAVIATE_API_KEY` | Yes | `<weaviate-cloud-api-key>` | Weaviate Cloud API key. |
| `WEAVIATE_COLLECTION_NAME` | Yes | `Patient360Chunks` | 384-dim Cosine collection (`Vectorizers.NONE`). |
| `EMBEDDING_MODEL_NAME` | No | `BAAI/bge-small-en-v1.5` | Default 384-dim CPU FastEmbed model. |
| `EMBEDDING_DIMENSIONS` | No | `384` | Must match Weaviate collection vector dimensions. |
| `ENABLE_CROSS_ENCODER_RERANKING` | No | `false` | Keep `false` on Render free tier (512 MB RAM limit). |
| `CORS_ORIGINS` | Yes | `https://patient360-omega.vercel.app` | Single HTTPS origin, CSV list, or JSON array (never `*` or `localhost`). |
| `CORS_ORIGIN_REGEX` | Optional | `^https://patient360-.*\.vercel\.app$` | Anchored `^https://` regex for Vercel preview URLs if needed. |
| `LLM_PROVIDER` | Yes | `gemini` | `mock` is strictly rejected in production. |
| `GEMINI_API_KEY` | Yes | `<gemini-api-key>` | Sent via `x-goog-api-key` header. |
| `GEMINI_MODEL` | Yes | `gemini-2.5-flash-lite` | Matches `config.py` and `render.yaml`. |
| `ALLOW_MOCK_IN_PRODUCTION` | Yes | `false` | Must be `false`. |
| `LLM_FALLBACK_TO_MOCK` | Yes | `false` | Must be `false`. |
| `STORAGE_MODE` | Yes | `ephemeral` (Render free) or `persistent` (Render Disk / Docker) | `persistent` requires a disk/volume mounted at `/var/data/...`. Free-tier `ephemeral` requires `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`; raw user uploads do not persist across restarts while Neon chunks & Weaviate vectors do (`restore_demo_assets` re-copies bundled synthetic PDFs). |
| `STORAGE_LOCAL_PATH` | Yes | `/tmp/patient360_documents` (ephemeral) or `/var/data/patient360_documents` (persistent) | Must start with `/var/data/` when `STORAGE_MODE=persistent`. |
| `EPHEMERAL_STORAGE_ACKNOWLEDGED` | Yes | `true` | Required when `STORAGE_MODE=ephemeral` in production. |
| `HF_HUB_DISABLE_XET` | Yes | `1` | Improves FastEmbed HuggingFace download reliability in containers. |

---

## 2. Vercel Frontend (`frontend/vercel.json`)

| Variable / Setting | Required | Value / Notes |
| :--- | :--- | :--- |
| `VITE_API_URL` | Optional | Leave empty (`""`) when using `frontend/vercel.json` same-origin `/api/*` rewrites to Render; otherwise set to `https://<render-service>.onrender.com`. |
| `vercel.json` rewrites | Yes | Rewrites `/api/*` and `/health/*` to `https://patient360-0uy1.onrender.com/...`. |
