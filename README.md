# Patient360

<p align="center">
  <img src="assets/hero_banner.svg" alt="Patient360 Banner" width="100%">
</p>

<p align="center">
  <strong>AI-assisted clinical record search, timeline review, and document summary app.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11">
  <img src="https://img.shields.io/badge/React-18%20%7C%20TypeScript-61DAFB?style=flat-square&logo=react&logoColor=black" alt="React 18 and TypeScript">
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Weaviate-Cloud-059669?style=flat-square" alt="Weaviate Cloud">
  <img src="https://img.shields.io/badge/Neon-PostgreSQL-00E599?style=flat-square" alt="Neon PostgreSQL">
</p>

> **Research & Portfolio Disclaimer:** Patient360 is a research and portfolio demonstration platform. It uses **synthetic patient records** (`SYNTH-10001` to `SYNTH-10004`) for app workflows and **license-verified CC-BY PubMed Central Open Access** literature for separate RAG evaluation. It is **not** clinically validated, approved, or certified as a medical device, and must not be used for real patient care or medical decisions.

---

## Live Demo

- **Web App:** [patient360-omega.vercel.app](https://patient360-omega.vercel.app/)
- **API:** [patient360-0uy1.onrender.com](https://patient360-0uy1.onrender.com)
- **Health Check:** [/api/v1/health/ready](https://patient360-0uy1.onrender.com/api/v1/health/ready) · [/health/release](https://patient360-0uy1.onrender.com/health/release)

*Note: Runs on free hosting. The backend may take a few seconds to wake up after sitting idle. On Render Free, user-uploaded PDFs clear on restart, while database records, vectors, and the 10 sample PDFs stay intact. Scanned image-only PDFs are not OCR-read on Render Free and are flagged for human review.*

---

## What It Does

- **PDF Records:** Upload, view, download, and delete patient PDFs (up to 25 MB) with duplicate detection, SHA-256 integrity checks, and provider-independent durable storage (`LocalStorageProvider` or S3/R2-compatible `ObjectStorageProvider`).
- **Cited AI Answers:** Searches PDFs using **Weaviate vector search + BM25 + RRF (`k=60`)**. Every answer links back to exact `[Doc, Page]` sources or says there is not enough evidence.
- **Automated Leakage-Controlled Evaluation:** Evaluates separated **Synthetic** and **Public Real-World (PMC OA CC-BY)** corpora with zero manual labeling via `python -m backend.evaluation.run`, reporting `R@1/5/10`, `P@5`, `MRR`, `nDCG@10`, faithfulness, citation metrics, abstention confusion metrics, and P50/P95 latency.
- **OCR Hardening:** Supports `tesseract-ocr` (bundled in `deployment/docker/backend.Dockerfile`) with timeout bounds, encrypted PDF detection, and honest failure reporting when Tesseract is absent.
- **Timeline & Conflicts:** Lists events in date order and flags mismatches (like allergy vs. medication conflicts).
- **Human-Checked Research Agent:** Runs a bounded LangGraph workflow that pauses for clinician approval before finishing.
- **Trial Comparison:** Extracts key study details (`FLAURA`, `EMPEROR-Reduced`, `DAPA-CKD`) into a side-by-side table with Markdown export.
- **Security & Roles:** JWT login with token revocation, role checks, and strict per-patient data isolation.

---

## Demo Roles

One-click sign-in is enabled on the public demo (`DEMO_ACCOUNTS_ENABLED=true`). Open signup and email OTP are turned off in production.

| Role | Name | Access |
| :--- | :--- | :--- |
| `doctor` | Dr. Evelyn Reed, MD | Full records, AI Q&A, timeline, trials, agent approval |
| `nurse` | Sarah Jenkins, RN | Care records, timelines, conflict alerts |
| `hospital_admin` | Marcus Vance, MHA | Metrics, audit logs, document controls |
| `patient` | Eleanor Vance | Own record only (`SYNTH-10001`) |
| `admin` | Alex Chen | System status, audit logs, evaluation lab |

---

## Tech Stack

| Part | Tool | Hosting / Role |
| :--- | :--- | :--- |
| Frontend | React 18, TypeScript, Tailwind CSS, Vite | Vercel Hobby (`frontend/`) |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic | Render Free (`render.yaml`) |
| Database | PostgreSQL 18 (Neon) | Neon Free (`sslmode=require`) |
| Vectors | Weaviate Cloud (`Patient360Chunks`, 384-d) | Weaviate Cloud Free |
| Search & AI | FastEmbed (`bge-small-en-v1.5`), BM25, Gemini (`gemini-3.5-flash-lite`) | CPU embeddings + Gemini API |
| Workflows | LangGraph | Multi-step review with approval gate |

---

## Project Structure

```text
Patient360/
├── backend/         # FastAPI app, auth, RAG, search, ingestion, agents
├── frontend/        # React + TypeScript + Vite web app
├── alembic/         # Database migrations
├── demo_data/       # 10 synthetic sample PDFs restored on startup
├── deployment/      # Docker Compose & Dockerfiles
├── docs/            # Architecture, deployment, env vars, security
├── evaluation/      # Quality evaluation benchmark runner
├── scripts/         # Safe demo data seed script
├── tests/           # Unit and integration tests
├── .env.example     # Safe sample config file
└── render.yaml      # Render backend blueprint
```

---

## Run Locally

**Needs:** Python `3.11+`, Node.js `20`, and Docker (optional, recommended).

```powershell
# 1. Clone and install
git clone https://github.com/Yanshuptl18/Patient360.git
cd Patient360

python -m venv .venv
.\.venv\Scripts\Activate.ps1   # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cd frontend
npm ci
cd ..

# 2. Copy sample config
cp .env.example .env
```

**Pick a database mode:**

- **With Docker (recommended):**
  ```powershell
  docker compose -f deployment/docker-compose.yml up -d
  alembic upgrade head
  python scripts/seed_demo_data.py
  ```
- **Without Docker (offline SQLite for dev/tests only):**
  Set `ALLOW_DEV_FALLBACKS=true`, `DATABASE_URL=sqlite:///./patient360_dev.db`, and `LLM_PROVIDER=mock` in `.env`, then run:
  ```powershell
  python scripts/seed_demo_data.py --skip-vectors
  ```

**Start the app:**

```powershell
# Terminal 1 — API (http://127.0.0.1:8000)
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Web app (http://localhost:5173)
cd frontend
npm run dev
```

---

## Tests & Checks

```powershell
# Backend
ruff check .
mypy backend
pytest -vv --tb=short

# Frontend
cd frontend
npm run type-check
npm run test
npm run build
```

---

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — How the parts fit together
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Free-tier hosting setup
- [docs/ENV_VARS.md](docs/ENV_VARS.md) — Environment variable list
- [docs/SECURITY.md](docs/SECURITY.md) — Key rules and JWT rotation
- [CONTRIBUTING.md](CONTRIBUTING.md) — Setup and PR checks
