# Patient360 Architecture

## Application components

- `frontend/` contains the React and TypeScript Vite single-page application.
- `backend/` contains the FastAPI API, authentication, document handling, OCR/extraction, ingestion jobs, retrieval, RAG, and health probes.
- PostgreSQL stores relational application data; Qdrant is the intended external vector store.
- Document files use the configured local storage adapter. The zero-cost Render Free demo runs with ephemeral `/tmp` storage (no disk): uploaded PDFs may be lost on restart, while the curated synthetic demo PDFs in `demo_data/documents` are restored at startup. A durable Render disk under `/var/data/` is only an option on paid plans and is never claimed when no disk is attached.
- Ingestion jobs currently run in the web service's in-process thread pool. They are not durable across restarts and there is no separate queue/worker service.

## Hosting

```text
Browser → Vercel frontend → Render FastAPI → existing PostgreSQL
                                      └──→ existing Qdrant
```

The intended production frontend is one Vercel project on `main`. The repository currently has two Vercel projects connected to the same repository; see [VERCEL_PROJECT_AUDIT.md](VERCEL_PROJECT_AUDIT.md). The documented URL is `https://frontend-roan-two-11.vercel.app`; a second production alias remains active pending project/domain approval.

Google Cloud is excluded from supported hosting.

## Production readiness

The live Render service currently uses SQLite, an embedded Qdrant fallback, local non-durable storage, and a mock LLM. Its component health probe incorrectly reports these substitutes as healthy. The repository changes in the audit branch make production configuration fail closed and return HTTP 503 from detailed readiness when dependencies are unavailable. They have not been deployed.

See [DEPLOYMENT.md](DEPLOYMENT.md), [RENDER_PRODUCTION_AUDIT.md](RENDER_PRODUCTION_AUDIT.md), and [PRODUCTION_SMOKE_TEST_REPORT.md](PRODUCTION_SMOKE_TEST_REPORT.md) for provider evidence and release blockers.
