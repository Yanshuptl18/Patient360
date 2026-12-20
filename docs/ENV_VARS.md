# Environment Variables

Keep real secrets in Render and Vercel dashboards only. Never commit them to Git.

## Render Backend (`render.yaml`)

| Variable | Required | Value / Note |
| :--- | :--- | :--- |
| `ENVIRONMENT` | Yes | `production` |
| `DEBUG` | Yes | `false` |
| `DEMO_MODE` | Yes | `false` |
| `DEMO_ACCOUNTS_ENABLED` | Yes | `true` (enables the 5 fake demo accounts) |
| `EXPOSE_DEV_OTP` | No | `false` |
| `ALLOW_DEV_FALLBACKS` | No | `false` |
| `SECRET_KEY` | Yes | 32+ random characters |
| `JWT_SECRET_KEY` | No | Optional 32+ char override for JWT signing |
| `METRICS_AUTH_TOKEN` | Yes | 32+ random chars (guards `/metrics` via `X-Metrics-Token`) |
| `DATABASE_URL` | Yes | Neon PostgreSQL URL (`?sslmode=require`) |
| `WEAVIATE_URL` | Yes | Weaviate Cloud cluster URL |
| `WEAVIATE_API_KEY` | Yes | Weaviate Cloud API key |
| `WEAVIATE_COLLECTION_NAME` | Yes | `Patient360Chunks` (384-d Cosine) |
| `EMBEDDING_MODEL_NAME` | No | `BAAI/bge-small-en-v1.5` |
| `EMBEDDING_DIMENSIONS` | No | `384` |
| `ENABLE_CROSS_ENCODER_RERANKING` | No | `false` (saves RAM on 512 MB Render Free) |
| `CORS_ORIGINS` | Yes | `https://patient360-omega.vercel.app` (no `*`) |
| `CORS_ORIGIN_REGEX` | No | Optional `^https://...` pattern for preview URLs |
| `LLM_PROVIDER` | Yes | `gemini` (`mock` blocked in production) |
| `GEMINI_API_KEY` | Yes | Sent in `x-goog-api-key` header |
| `GEMINI_MODEL` | Yes | `gemini-3.5-flash-lite` |
| `ALLOW_MOCK_IN_PRODUCTION` | Yes | `false` |
| `LLM_FALLBACK_TO_MOCK` | Yes | `false` |
| `STORAGE_MODE` | Yes | `ephemeral` (Render Free) or `persistent` (`/var/data/...`) |
| `STORAGE_LOCAL_PATH` | Yes | `/tmp/patient360_documents` (ephemeral) or `/var/data/patient360_documents` |
| `EPHEMERAL_STORAGE_ACKNOWLEDGED` | Yes | `true` when `STORAGE_MODE=ephemeral` |
| `HF_HUB_DISABLE_XET` | Yes | `1` (more reliable model downloads) |

## Vercel Frontend (`frontend/vercel.json`)

| Setting | Required | Note |
| :--- | :--- | :--- |
| `VITE_API_URL` | No | Leave empty when using `vercel.json` rewrites |
| `vercel.json` rewrites | Yes | Sends `/api/*` and `/health/*` to `https://patient360-0uy1.onrender.com` |
