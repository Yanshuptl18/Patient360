# Patient360

<p align="center">
  <img src="assets/hero_banner.svg" alt="Patient360 Platform Hero Banner" width="100%">
</p>

<p align="center">
  <strong>Evidence-Grounded Healthcare Intelligence &amp; Clinical Knowledge Synthesis Platform</strong>
</p>

<p align="center">
  <a href="https://python.org"><img src="https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11"></a>
  <a href="https://react.dev"><img src="https://img.shields.io/badge/Frontend-React%2018%20%7C%20TypeScript-61DAFB?style=flat-square&logo=react&logoColor=black" alt="React 18 & TypeScript"></a>
  <a href="https://fastapi.tiangolo.com"><img src="https://img.shields.io/badge/Backend-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="https://weaviate.io"><img src="https://img.shields.io/badge/Vectors-Weaviate%20Cloud-059669?style=flat-square" alt="Weaviate Cloud"></a>
  <a href="https://neon.tech"><img src="https://img.shields.io/badge/Database-Neon%20PostgreSQL-00E599?style=flat-square" alt="Neon PostgreSQL"></a>
</p>

---

## Live Portfolio Deployment

Patient360 is a publicly accessible portfolio demonstration built entirely on zero-cost cloud tiers using **synthetic patient data only**:

- **Live Frontend (Vercel Hobby):** [https://patient360-omega.vercel.app/](https://patient360-omega.vercel.app/)
- **Backend API (Render Free):** [https://patient360-0uy1.onrender.com](https://patient360-0uy1.onrender.com)
- **Release Probe:** [https://patient360-0uy1.onrender.com/health/release](https://patient360-0uy1.onrender.com/health/release)
- **Component Readiness Probe:** [https://patient360-0uy1.onrender.com/api/v1/health/ready](https://patient360-0uy1.onrender.com/api/v1/health/ready)
- **Source Repository:** [https://github.com/Yanshuptl18/Patient360](https://github.com/Yanshuptl18/Patient360)

> **Free-Tier Storage & OCR Limitations:** Render Free runs without a persistent disk (`STORAGE_MODE=ephemeral`, `/tmp/patient360_documents`). Arbitrary uploaded PDFs are temporary across container restarts, while Neon database records, Weaviate Cloud vectors, and the 10 curated synthetic PDFs in [`demo_data/documents`](demo_data/documents) (restored at startup via `restore_demo_assets()`) persist. Render's native Python runtime also runs with `ocr_tesseract_available: false`; scanned image-only PDFs safely return empty text with `requires_human_verification=true` rather than fabricated text or confidence scores.

---

## Clinical Notice & Portfolio Disclaimer

Patient360 is an informational retrieval and synthesis **portfolio demonstration** using exclusively synthetic clinical records (`SYNTH-10001` through `SYNTH-10004`) and landmark published clinical trial summaries. It is not an FDA-cleared medical device and must never be used with real protected health information (PHI) or for real clinical decision-making.

---

## Core Features

- **Medical Document Management:** Upload, view, download, and delete clinical PDFs up to 25 MB with SHA-256 content-hash deduplication and physical page coordinate preservation.
- **Hybrid RAG Retrieval & Grounded Citations:** Combines 384-dimensional FastEmbed dense vector search in Weaviate (`Patient360Chunks`) with Okapi BM25 lexical scoring and Reciprocal Rank Fusion ($k=60$). Answers are anchored to `[Doc, Page]` citations with verbatim quote inspection and plain abstention (`Insufficient evidence documented in available records.`) when evidence is absent.
- **Longitudinal Clinical Timeline & Contradictions:** Chronologically extracts diagnoses, medications, procedures, encounters, and labs, separates event dates from document dates, and surfaces cross-document contradictions (such as allergy vs. medication conflicts or serial LVEF changes).
- **Bounded Clinical Research Assistant:** LangGraph state-machine workflow enforcing iteration and timeout limits with a mandatory human-in-the-loop clinical approval gate before finalization.
- **Biomedical Research Matrix:** Extracts Population, Intervention, Comparator, and Outcomes (PICO) attributes from clinical trial PDFs (`FLAURA`, `EMPEROR-Reduced`, `DAPA-CKD`) into a side-by-side comparison matrix with Markdown export.
- **RBAC, Patient Isolation & Telemetry:** JWT authentication, persisted token revocation, role-based access controls, strict server-side patient data isolation, Prometheus `/metrics`, and a 50-item quality evaluation lab.

---

## Architecture & Tech Stack

```text
Browser
  └─> Vercel Hobby (React 18, TypeScript, Vite) ──[/api/*, /health* rewrites]──> Render Free (FastAPI, Python 3.11)
                                                                                   ├── Neon Free PostgreSQL (sslmode=require)
                                                                                   ├── Weaviate Cloud Free (Patient360Chunks, 384-d)
                                                                                   ├── FastEmbed CPU (BAAI/bge-small-en-v1.5)
                                                                                   ├── Google Gemini (gemini-3.5-flash-lite)
                                                                                   └── Ephemeral PDF Cache (/tmp/patient360_documents)
```

| Layer | Technology / Service | Production Role |
| :--- | :--- | :--- |
| **Frontend** | React 18, TypeScript, Tailwind CSS, Vite | Vercel Hobby (`frontend/`, rewrites configured in `frontend/vercel.json`) |
| **Backend API** | FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic | Render Free single-worker ASGI service (`render.yaml`) |
| **Relational DB** | PostgreSQL 16 (Neon Free, `sslmode=require`) | Users, tokens, patients, documents, chunks, events, studies, workflows, audit logs |
| **Vector DB** | Weaviate Cloud Free (`Patient360Chunks`) | 384-dim Cosine collection (`Vectorizers.NONE`, tenant-filtered hybrid RAG) |
| **Embeddings & Search** | FastEmbed (`BAAI/bge-small-en-v1.5`) + Okapi BM25 | CPU dense embeddings fused with sparse BM25 via RRF ($k=60$) |
| **LLM Gateway** | Google Gemini (`gemini-3.5-flash-lite`) | Production synthesis & extraction (local Ollama `qwen3:4b` & `mock` are dev/test-only) |
| **Workflow Engine** | LangGraph | Bounded multi-step research workflow with human clinical review gate |

---

## Synthetic Demo Accounts & Role-Based Access

The hosted demonstration uses one-click **Demo Access Portal** authentication (`DEMO_ACCOUNTS_ENABLED=true`, `/api/v1/auth/demo-roles`, `/api/v1/auth/demo-login`). Public registration and legacy email OTP endpoints are disabled in production (`503 OTP_UNAVAILABLE`).

| Persona | Role Key | Scope & Capabilities |
| :--- | :--- | :--- |
| **Dr. Evelyn Reed, MD** | `doctor` | Full authorized patient dossiers, RAG citations, timeline contradictions, research matrix, agent review approval |
| **Sarah Jenkins, RN** | `nurse` | Care cohort records, longitudinal medication timelines, contradiction alerts |
| **Marcus Vance, MHA** | `hospital_admin` | Operational metrics, audit logs (`/api/v1/auth/audit-logs`), document governance |
| **Eleanor Vance** | `patient` | Strictly isolated to personal dossier (`SYNTH-10001`); cross-patient requests blocked with HTTP `403` |
| **Alex Chen** | `admin` (`system_admin`) | System diagnostics, audit logs, 50-item quality evaluation lab |

---

## Local Development Setup

### Prerequisites

- Python `3.11+`
- Node.js `20`
- Docker Desktop (recommended for local PostgreSQL 16 + Weaviate 1.24.0)

### 1. Clone & Install Dependencies

```powershell
git clone https://github.com/Yanshuptl18/Patient360.git
cd Patient360

python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

cd frontend
npm ci
cd ..
```

### 2. Configure Environment & Backing Services

```powershell
cp .env.example .env
```

Choose **one** local database/vector mode:

- **Option A — Local Docker PostgreSQL + Weaviate (Recommended, matches production semantics):**
  ```powershell
  docker compose -f deployment/docker-compose.yml up -d
  alembic upgrade head
  python scripts/seed_demo_data.py
  ```
- **Option B — Offline SQLite Fallback without Docker (dev/test only):**
  In `.env`, set `ALLOW_DEV_FALLBACKS=true` and `DATABASE_URL=sqlite:///./patient360_dev.db` (keep `LLM_PROVIDER=mock`), then run:
  ```powershell
  python scripts/seed_demo_data.py --skip-vectors
  ```

> Production mode (`ENVIRONMENT=production`) strictly rejects SQLite, `LLM_PROVIDER=mock`, `LLM_FALLBACK_TO_MOCK=true`, `DEMO_MODE=true`, `ALLOW_DEV_FALLBACKS=true`, and wildcard CORS origins.

### 3. Start Backend & Frontend Dev Servers

```powershell
# Terminal 1 — FastAPI Backend (http://127.0.0.1:8000)
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — React Frontend (http://localhost:5173, proxies /api & /health to :8000)
cd frontend
npm run dev
```

---

## Optional Self-Hosted Docker Blueprint

`deployment/docker-compose.prod.yml` is provided as a self-hosted multi-container blueprint (Nginx + Vite frontend, FastAPI backend with `tesseract-ocr`, and PostgreSQL 16). It is syntax-validated in CI and **not** the active Render + Vercel production deployment. Running it requires setting `POSTGRES_PASSWORD`, `WEAVIATE_URL`, `WEAVIATE_API_KEY`, `SECRET_KEY`, and `GEMINI_API_KEY` before starting:

```powershell
docker compose -f deployment/docker-compose.prod.yml config --quiet
```

---

## Verification Commands

```powershell
# Backend quality & offline deterministic suite
ruff check .
mypy backend
pytest -vv --tb=short

# Frontend type-check, unit tests & production bundle
cd frontend
npm run type-check
npm run test
npm run build
cd ..
```

---

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — Verified production system topology and service boundaries
- [DEPLOYMENT.md](DEPLOYMENT.md) — Vercel + Render + Neon + Weaviate deployment configuration
- [PRODUCTION_ENVIRONMENT_VARIABLES.md](PRODUCTION_ENVIRONMENT_VARIABLES.md) — Production variable reference (no secrets committed)
- [CONTRIBUTING.md](CONTRIBUTING.md) — Local setup and pull request checks
- [SECRETS_AND_KEY_ROTATION.md](docs/security/SECRETS_AND_KEY_ROTATION.md) — Key entropy and zero-downtime JWT rotation protocol
