# Patient360 Architecture

## System Topology

Patient360 is a portfolio clinical intelligence platform deployed on a free-tier, fail-closed cloud topology:

```text
Browser
  └─> Vercel Hobby Frontend (React 18 + TypeScript + Vite)
        │  rewrites /api/*, /health*, /docs, /openapi.json
        ▼
      Render Free Backend (FastAPI + uvicorn single worker)
        ├──> Neon Free PostgreSQL (sslmode=require: users, patients, documents, chunks, events, studies, workflows, audit logs)
        ├──> Weaviate Cloud Free (Patient360Chunks: 384-dim Cosine vectors, BAAI/bge-small-en-v1.5)
        ├──> Google Gemini API (gemini-3.5-flash-lite free tier; mock/Ollama disabled in production)
        └──> Ephemeral Local Storage (/tmp/patient360_documents; curated PDFs restored on startup)
```

## Key Architectural Components

1. **Frontend (`frontend/`)**
   - Single-page React 18 / TypeScript / Tailwind CSS application built with Vite.
   - Connects to the backend through a centralized typed client (`frontend/src/services/api.ts`), using `frontend/vercel.json` same-origin rewrites (`/api/*`, `/health*`, `/docs`, `/openapi.json`) to `https://patient360-0uy1.onrender.com` in production and `vite.config.ts` proxy rules (`http://127.0.0.1:8000`) during local development.
   - Authenticates exclusively through the five fixed demonstration personas via `LoginModal` and `DemoRoleSelector`.

2. **Backend API (`backend/`)**
   - FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic migrations.
   - Enforces JWT authentication, token revocation persistence, RBAC across the five demo roles (`doctor`, `nurse`, `hospital_admin`, `patient`, `admin`), and server-side patient-level tenant isolation on both PostgreSQL queries and Weaviate search filters.
   - Production startup (`Settings.validate_production_safety()` in `backend/core/config.py`) fails closed on SQLite, mock LLM providers, `DEMO_MODE=true`, `DEBUG=true`, insecure `SECRET_KEY`, missing Weaviate credentials, or non-HTTPS/wildcard `CORS_ORIGINS`.

3. **Document Ingestion, Storage & OCR (`backend/ingestion/`, `backend/documents/`, `backend/demo/`)**
   - PDFs up to 25 MB are hashed with SHA-256 for deduplication and extracted per page using PyMuPDF (`fitz`).
   - Background ingestion runs in an in-process `ThreadPoolExecutor` with lease-based recovery at startup (`recover_stale_jobs`). There is no separate queue/worker service.
   - On Render Free, raw PDF binaries are written to ephemeral `/tmp/patient360_documents` (`STORAGE_MODE=ephemeral`, `EPHEMERAL_STORAGE_ACKNOWLEDGED=true`) and do not persist across container restarts. When `DEMO_ACCOUNTS_ENABLED=true`, `restore_demo_assets()` idempotently restores the 10 curated synthetic PDFs from `demo_data/documents/` on startup.
   - Render's native Python runtime reports `ocr_tesseract_available: false`; scanned image-only PDFs return safe empty text with `requires_human_verification=true` rather than fabricated text or confidence scores.

4. **Hybrid Retrieval, Citations & Agentic Workflows (`backend/retrieval/`, `backend/rag/`, `backend/agents/`, `backend/timeline/`, `backend/research/`)**
   - Dense retrieval via FastEmbed (`BAAI/bge-small-en-v1.5`, 384 dimensions) in Weaviate (`Patient360Chunks`) fused with Okapi BM25 via Reciprocal Rank Fusion (`k=60`).
   - Answers are strictly grounded to `[Doc: ..., Page: ...]` passages, verified against retrieved quotes, and abstain plainly when supporting evidence is absent.
   - Longitudinal clinical events distinguish event dates from documentation dates and flag cross-document contradictions; LangGraph research assistant workflows enforce bounded iteration limits and a mandatory human clinical approval gate.

5. **Verified Live Deployment & Documentation**
   - Live Frontend: `https://patient360-omega.vercel.app/`
   - Live Backend Release Probe: `https://patient360-0uy1.onrender.com/health/release`
   - Live Backend Readiness Probe: `https://patient360-0uy1.onrender.com/api/v1/health/ready`
   - Deployment configuration & secrets guidance: see [DEPLOYMENT.md](DEPLOYMENT.md), [PRODUCTION_ENVIRONMENT_VARIABLES.md](PRODUCTION_ENVIRONMENT_VARIABLES.md), and [SECRETS_AND_KEY_ROTATION.md](docs/security/SECRETS_AND_KEY_ROTATION.md).
