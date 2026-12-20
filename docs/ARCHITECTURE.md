# Architecture

Simple overview of how Patient360 runs in production.

## System Flow

```text
Browser
  └─> Vercel Hobby (React 18 + TypeScript + Vite)
        │  forwards /api/*, /health*, /docs, /openapi.json
        ▼
      Render Free (FastAPI, 1 uvicorn worker)
        ├──> Neon Free PostgreSQL (users, patients, PDFs, chunks, events, logs)
        ├──> Weaviate Cloud Free (Patient360Chunks, 384-d Cosine vectors)
        ├──> Google Gemini API (gemini-3.5-flash-lite)
        └──> Temp PDF Folder (/tmp/patient360_documents)
```

## Main Parts

| Part | Folder | What It Does |
| :--- | :--- | :--- |
| Web App | `frontend/` | Single-page React app using `frontend/src/services/api.ts` and `frontend/vercel.json` rewrites. |
| API & Auth | `backend/api/`, `backend/auth/` | FastAPI routes, JWT login, token revocation, 5 demo roles, and strict per-patient checks. |
| Config Guards | `backend/core/config.py` | Blocks SQLite, `mock` LLM, `DEBUG=true`, weak secrets, and wildcard CORS in production. |
| PDF & Storage | `backend/ingestion/`, `backend/documents/` | Validates PDFs (up to 25 MB), hashes with SHA-256, extracts text with PyMuPDF (`fitz`). |
| Search & AI | `backend/retrieval/`, `backend/rag/` | Combines FastEmbed vectors in Weaviate + BM25 via RRF (`k=60`). Checks quotes and says when evidence is missing. |
| Agents & Timeline | `backend/agents/`, `backend/timeline/` | Tracks dated events, flags conflicts, and runs a LangGraph flow with human approval. |

## Free-Tier Notes

- **Background Jobs:** Ingestion runs inside the API process (`ThreadPoolExecutor`) with startup recovery for stuck jobs. No separate worker server.
- **Storage:** `/tmp/patient360_documents` clears when Render restarts. The 10 sample PDFs in `demo_data/documents/` restore automatically on startup when `DEMO_ACCOUNTS_ENABLED=true`.
- **OCR:** Tesseract is not installed on Render Free (`ocr_tesseract_available: false`). Scanned-only PDFs return empty text with `requires_human_verification=true`.

## More Docs

- [DEPLOYMENT.md](DEPLOYMENT.md) — Hosting setup
- [ENV_VARS.md](ENV_VARS.md) — Environment variables
- [SECURITY.md](SECURITY.md) — Secret rules and key rotation
