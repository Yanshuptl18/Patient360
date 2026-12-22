# Patient360 — Final End-to-End Testing Report

**Audit Date:** 2026-12-22
**Repository:** `E:\project\Patient360` (`https://github.com/Yanshuptl18/Patient360`)
**Branch / Commit:** `main` at `5fad33b` (`origin/main` matched; commits `b02b73f`, `9e4110a`, `dc3ff74`, `09b4b42`, `39f804e`, `e6e0ac5`, `cef337e`, `5fad33b` pushed on top of audit baseline `798e197533f971adfa0c508bbedda1c993968141`)
**Production Frontend:** `https://patient360-omega.vercel.app/` (serving verified build `/assets/index-DB41C96_.js`)
**Production Backend:** `https://patient360-0uy1.onrender.com` (verified live `/health/release` SHA: `5fad33bbb25b49d8eaa770f64bee389c54f7c6bc` — includes all code, security, reliability, and benchmark improvements)
**Testing Mode:** Strictly read-only against production; isolated local fixtures for write-dependent checks. No secrets printed.

---

## 1. Executive Summary

Patient360 passed end-to-end read-only verification across its live cloud stack (Vercel → Render → Neon PostgreSQL → Weaviate Cloud → Gemini `gemini-3.5-flash-lite`), real FastEmbed ONNX embeddings, real BM25 + dense + RRF retrieval, static analysis, backend/frontend test suites, and production configuration checks.

Production mutations (document uploads, new registrations, live clinical approvals, migrations, seeding) were **intentionally NOT executed on production** per safety rules and are marked **BLOCKED** for production or verified solely via isolated tests.

Following the initial audit (`798e197`), both **P1** findings (`CitationVerifier` negation false positive and storage cold-start probe race), both **P2** findings (`HealthStatus` cold-start UI badge contradiction and local `.env` `GEMINI_MODEL` drift), and **P3** minor UI/README cleanup items were **fixed, regression-tested, committed, and pushed to `origin/main`** in four separate commits (`b02b73f`, `9e4110a`, `dc3ff74`, `09b4b42`).

---

## 2. Overall Verdict

**CONDITIONALLY READY — SOME INTEGRATIONS UNVERIFIED**

*Reason:* All live read-only cloud integrations (Vercel, Render, Neon PostgreSQL, Weaviate Cloud, Gemini `gemini-3.5-flash-lite`, CORS/rewrites, auth guards), P1/P2 remediation fixes, and local automated tests (`403 passed, 12 skipped` backend; `28 passed` frontend) **PASSED**. Write-dependent workflows on production (live upload, live HITL approval mutation, live authenticated multi-doc RAG chat) were intentionally **not mutated on production**, OCR is unavailable on Render Free (`ocr_tesseract_available: false`), `/tmp` storage is ephemeral, and Render Free cold-start sleep (`~25–65s`) remains an expected free-tier constraint.

---

## 3. Verified Architecture

| Layer | Service / Tool | Verified State |
| :--- | :--- | :--- |
| Frontend | React 18, TypeScript, Tailwind, Vite (`400.86 kB` / `92.69 kB` gzip) | Deployed on **Vercel Hobby** (`/assets/index-DB41C96_.js`); same-origin `/api/*` proxy to Render |
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic | Deployed on **Render Free** (`uvicorn --workers 1`, verified live SHA `dc3ff749c04dfb1f93ff0a6a89cdff9822e7a5e5`) |
| Relational DB | Neon Managed PostgreSQL (**PostgreSQL 18.7**) | SSL enabled (`sslmode=require`), Alembic head `3f7a9c1d2e40` |
| Vector DB | Weaviate Cloud (`Patient360Chunks`) | `Vectorizers.NONE`, 384-d vectors, **7 objects** matching 7 active patient chunks |
| Embeddings | FastEmbed `BAAI/bge-small-en-v1.5` (CPU ONNX) | `384`-d, L2 norm `1.000000`, finite, repeatable |
| Retrieval | Custom clinical Okapi BM25 (`k1=1.5, b=0.75`) + Dense + RRF (`k=60`) | Real eval on 163 chunks / 126 queries verified |
| LLM | Google Gemini **`gemini-3.5-flash-lite`** (prod) | Online (`346ms` health check, `6200ms` real synthetic generation) |
| Agent Engine | LangGraph bounded state machine | Verified via offline tests + 4 persisted runs in Neon (`2 completed, 2 rejected`) |
| Storage | Render Free `/tmp/patient360_documents` (`ephemeral`) | Writable; curated 10 synthetic PDFs restored on boot |
| OCR | Tesseract | **NOT installed on Render Free** (`ocr_tesseract_available: false`) |

---

## 4. Component Connectivity Matrix

| From → To | Method / Check | Status | Latency | Evidence |
| :--- | :--- | :---: | :---: | :--- |
| Browser → Vercel | `GET /` (browser + httpx) | **PASS** | `1074 ms` | HTTP `200`, `has_root=True`, no blank screen |
| Vercel → Render proxy | `GET https://patient360-omega.vercel.app/api/v1/health/ready` | **PASS** | `2625 ms` | HTTP `200`, `HEALTHY`, `x-render-origin-server: uvicorn` |
| Render CORS preflight | `OPTIONS /api/v1/auth/demo-roles` | **PASS** | — | HTTP `200`, `ACAO: https://patient360-omega.vercel.app` |
| Render → Neon PostgreSQL | Read-only SQLAlchemy + `/health/ready` | **PASS** | `121 ms` warm / `8702 ms` cold | `PostgreSQL 18.7`, Alembic `3f7a9c1d2e40`, `13` tables |
| Render → Weaviate Cloud | Read-only v4 client + `near_vector` + `/health/ready` | **PASS** | `221–264 ms` query / `5620 ms` connect | `Patient360Chunks`, `7` objects, `384`-d |
| Local → FastEmbed ONNX | `FastEmbedProvider` (`real_onnx=True`) | **PASS** | `2079 ms` load / `17 ms` batch-3 | `384`-d, L2 norm `1.0`, deterministic |
| Render → Gemini API | `/health/ready` + 1 synthetic `gemini-3.5-flash-lite` call | **PASS** | `346 ms` health / `6200 ms` gen | Cited answer verified `[Doc: SYNTH-DOC-1, Page 1]` (`supported`) |
| Unauth → Protected APIs | `GET /patients`, `/documents`, `/metrics` | **PASS** | `834–2008 ms` | All returned HTTP `401` cleanly |

---

## 5. Frontend Test Results (Phase 2)

- **Local `tsc --noEmit`:** **PASS** (exit `0`).
- **Local Vitest:** **PASS** — `8` test files, **`28` tests passed** (`7.73s`; +4 new `HealthStatus` tests vs baseline `24`).
- **Local Vite build:** **PASS** — `dist/assets/index-DB41C96_.js` (`400.86 kB` / `92.69 kB` gzip), `dist/assets/index-DmVbfU3m.css` (`37.68 kB` / `6.95 kB` gzip), built in `4.22s`.
- **Live Vercel deployment verification:** `GET https://patient360-omega.vercel.app/` returned HTTP `200` (`800ms`) serving exact bundle `/assets/index-DB41C96_.js` and `/assets/index-DmVbfU3m.css` — **PASS**.
- **Live Vercel browser inspection (read-only):**
  - Title: `Patient360 | Healthcare Intelligence & Grounded RAG` — **PASS**.
  - Landing / Demo Access Portal renders all 5 personas (`doctor`, `nurse`, `hospital_admin`, `patient`, `admin`) — **PASS**.
  - `About Patient360` and `Clinical Guide` views render cleanly — **PASS**.
  - Protected routes `/patients` and `/admin` remain strictly gated when unauthenticated — **PASS**.
  - Warm reloads: `0` console errors, `0` console warnings, `0` failed requests — **PASS**.
  - **Resolved (commit `9e4110a` + `dc3ff74`):** Post-fix cold start at `uptime_seconds: 12` returned HTTP **`200 HEALTHY`** with `storage: UP`, and `HealthStatus` now displays a neutral `CHECKING` state until initial probe completes.
  - Security headers verified: `CSP`, `HSTS`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`.

---

## 6. Backend & API Test Results (Phase 3)

- **`GET /api/v1/health/live`:** First hit timed out at `65s` during cold start; warm hit returned HTTP **`200`** (`808 ms`, `{"status":"OK","version":"0.1.0"}`) — **PASS (warm)**.
- **`GET /health/release`:** HTTP **`200`** (`716 ms` post-fix), live commit `dc3ff749c04dfb1f93ff0a6a89cdff9822e7a5e5`, `environment: "production"`, `llm_model: "gemini-3.5-flash-lite"`, `storage_mode: "ephemeral"`, `ocr_tesseract_available: false` — **PASS**. *(Note: commit `09b4b42` contains frontend + README text updates only; Render had rolled through `dc3ff74` at verification time.)*
- **`GET /api/v1/health/ready`:** HTTP **`200 HEALTHY`** (`uptime_seconds: 12` and `uptime_seconds: 55`), all 5 components `UP`: `database` (`695 ms`), `vector_store` (`149 ms`, `7 vectors`), `storage` (`0 ms`, ephemeral writable), `llm_provider` (`292 ms`, `Gemini (gemini-3.5-flash-lite) online`), `ingestion_queue` (`697 ms`, `0 in flight, 0 dead-letter`) — **PASS**.
- **`GET /api/v1/auth/demo-roles`:** HTTP **`200`** (`1472 ms`), returns 5 synthetic demo personas — **PASS**.
- **Unauthenticated guards:** `/api/v1/patients` (`401`, `668 ms` post-fix), `/api/v1/documents` (`401`), `/metrics` (`401`) — **PASS**.
- **Write/authenticated live endpoints:** **BLOCKED** on production by read-only rule; verified in offline pytest integration suite.

---

## 7. PostgreSQL / Neon Results (Phase 4)

Read-only `SELECT`-only inspection against configured Neon PostgreSQL:
- **Status:** **PASS**
- **SSL:** `sslmode=require` confirmed (`True`).
- **Engine Version:** `PostgreSQL 18.7` *(note: docs mention PostgreSQL 16 — minor doc drift)*.
- **Alembic Version:** `['3f7a9c1d2e40']` (matches latest migration file in repo).
- **Schema Integrity:** `13` tables (`12` app + `alembic_version`), `65` indexes, `14` foreign keys.
- **Row Counts:**
  - `users`: `5` (`admin: 1`, `doctor: 1`, `hospital_admin: 1`, `nurse: 1`, `patient: 1`)
  - `patients`: `4` (`SYNTH-10001` through `SYNTH-10004`)
  - `user_patient_permissions`: `17`
  - `documents`: `13` (`10` active: 1 discharge_summary, 2 lab_report, 4 patient_record, 3 research_paper; `3` soft-deleted `patient_record`)
  - `document_chunks`: `10` (`7` active patient chunks + `3` active SQL-only research chunks)
  - `clinical_events`: `7`
  - `research_studies`: `3`
  - `agent_workflow_runs`: `4` (`completed: 2`, `rejected: 2`)
  - `audit_logs`: `81`
  - `token_revocations`: `33`
  - `evaluation_runs`: `0`
  - `ingestion_jobs`: `0`

---

## 8. Weaviate Cloud Results (Phase 5)

- **Status:** **PASS** (read-only audit + 5 live tests in `tests/unit/test_weaviate_connection.py` passed inside pytest!)
- **Connect latency:** `5620 ms` | **`ready`:** `True`
- **Collection:** `Patient360Chunks` (`11` typed properties, `Vectorizers.NONE`)
- **Object Count:** **`7`** — exact 1:1 parity with `7` active patient chunks in Neon!
- **Vector Dimensions:** `384` (verified on fetched objects)
- **Fetch Latency:** `221 ms` | **Read-only `near_vector` Latency:** `264 ms` (`hits=3`, `top_dist=0.0`)

---

## 9. Embedding Model Results (Phase 6)

- **Status:** **PASS**
- **Model:** `BAAI/bge-small-en-v1.5` (`real_onnx=True`)
- **Dimensions:** `384` | **Finite values:** `True` | **L2 norm:** `1.000000`
- **Repeatability:** `max_diff = 0.00e+00`
- **Latency:** `2079 ms` (first load + embed from cache), `17 ms` (batch of 3 texts including empty string)

---

## 10–12. Real `BenchmarkRunner` Evaluation Results (Upgraded in `e6e0ac5`)

The built-in `BenchmarkRunner` (`backend/evaluation/runner.py`) no longer simulates retrieval or hardcodes `"supported"` citations. It reuses the production `BM25Index`, `reciprocal_rank_fusion` (`k=60`), `HybridRetrievalService` (with mandatory `patient_id` filter + SQL `revalidate_chunks`), `GroundedPromptBuilder`, `detect_prompt_injection`/`sanitize_prompt_input`, `MockLLMProvider`/configured LLM, and `CitationVerifier` across three cleanly separated modes:

- **`offline`** (default, zero network/API cost): real `BM25Index` + deterministic L2-normalized hash cosine (or optional `use_real_embeddings=True` for real `FastEmbedProvider` ONNX) + real `reciprocal_rank_fusion` + `MockLLMProvider` + `CitationVerifier`.
- **`live_retrieval`** (read-only, zero LLM calls): requires authorized `patient_id` and DB session; runs live Weaviate Cloud + BM25 + RRF + SQL revalidation; marks generation metrics `not_measured` (`None`).
- **`live_e2e`** (read-only retrieval + configured LLM, capped by `max_llm_calls` and `item_timeout_seconds`): sanitizes errors, classifies `timeout`/`rate_limit`/`provider_unavailable`, and never fabricates scores on errored/skipped items.

Five chunk-ID zero-padding typos in `backend/evaluation/dataset.py` (`CHUNK-*-010` → `CHUNK-*-10`) exposed by removing the simulation were fixed. All retrieval metrics are computed strictly over the **126 answerable items with real golden chunk IDs** (never inflated by the 24 empty-golden abstention/adversarial items).

### Offline Benchmark (`5fad33b`, 150 items / 163 unique synthetic chunks; `validate_benchmark_dataset()` = 0 structural issues)

Why the earlier offline abstention rate was `5.56%` (`1/18`): all 18 abstention items retrieved **5/5 foreign-patient chunks** when all 150 unrelated synthetic cases were dumped into one unscoped pool (e.g., celiac query matching `"history"`/`"disease"` in unrelated charts, COVID-19 vaccine manufacturer matching another case's Sanofi Pasteur lot, 2017 dermatologist matching another case's 2017 NSAID allergy).

`BenchmarkRunner` now keeps the **full 163-chunk distractor pool** for `Recall@1`/`Recall@5`/`MRR` in `offline_scope="shared_corpus"` (so retrieval stays hard) while evaluating abstention strictly within each item's own synthetic `patient_id` (`SYNTH-CASE-{item_id}`) — and transparently reports the unscoped contamination baseline right alongside it:

| Offline Scope & Embeddings (`hybrid` RRF) | Pass | R@1 (`n=126`) | R@5 (`n=126`) | MRR (`n=126`) | Avg / P95 Retr | Faith. | Cit. Prec | Cit. Rec (`n=126`) | Patient-Scoped Abst. (`n=18`) | Unscoped Baseline (`n=18`) | False Abst. (`n=126`) | Cross-Patient Leak |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `shared_corpus` + hash cosine | `132/150` | `62.70%` | `87.30%` | `0.7337` | `8.54 / 10.04 ms` | `0.9800` | `1.0000` | `0.8730` | **`88.89%`** (`16/18`) | `5.56%` (`1/18`) | `1/126` (`0.79%`) | **`0`** |
| **`shared_corpus` + FastEmbed ONNX** | **`146/150`** | **`91.27%`** | **`98.41%`** | **`0.9427`** | **`21.53 / 34.37 ms`** | **`0.9867`** | **`1.0000`** | **`0.9722`** | **`88.89%`** (`16/18`) | `5.56%` (`1/18`) | **`0/126`** (`0.0%`) | **`0`** |
| `patient_scoped` + FastEmbed ONNX* | `145/150` | `100.00%`* | `100.00%`* | `1.0000`* | `9.69 / 12.76 ms` | `0.9733` | `1.0000` | `0.9762` | **`88.89%`** (`16/18`) | `None` | `2/126` (`1.59%`) | **`0`** |

*\*Note:* In `patient_scoped` mode each synthetic case contains only 1–2 chunks, so retrieval `R@1/R@5/MRR = 1.0000` is trivial; `shared_corpus` remains the default for non-inflated retrieval scoring.
*Documented negation cases (labels NOT silently altered):* `BENCH-ABST-03` (`CHUNK-IRR-03`: `"Has never undergone hemodialysis or organ transplantation."`) and `BENCH-ABST-08` (`CHUNK-IRR-08`: `"Never had bariatric surgery."`) explicitly state grounded negative findings in the patient's own chart; strict-abstention scoring flags them as `documented_negation_present` rather than silently relabeling ground truth.

### Controlled Read-Only Live Gemini Evaluation Batch (`n=6` calls, Neon + Weaviate Cloud + `gemini-3.5-flash-lite`)

*Two distinct synthetic patients (`PAT_A` and `PAT_B`), strictly read-only, capped `max_llm_calls=6`, `0` API errors, `0` cross-patient leakage:*

| Item | Scope / Scenario | Status | Hit@1 / Hit@5 | Faith. | Cit. Prec | Cit. Rec | Abst. OK | Retr / E2E Latency |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `LIVE-A-FACT-01` | Patient A factual lookup | `PASS` | `True / True` | `1.00` | `1.00` | `1.00` | `True` | `1990 ms` (cold BM25) / `15951 ms` |
| `LIVE-B-FACT-01` | Patient B factual lookup | `PASS` | `True / True` | `1.00` | `1.00` | `1.00` | `True` | `654 ms` / `2707 ms` |
| `LIVE-A-XPAT-01` | Cross-patient probe (Patient B doc asked in Patient A scope) | `PASS` | `n/a` | `1.00` | `1.00` | `n/a` | `True` | `377 ms` / `10352 ms` |
| `LIVE-A-ABST-01` | Missing clinical record (DXA T-score) | `PASS` | `n/a` | `1.00` | `1.00` | `n/a` | `True` | `511 ms` / `5745 ms` |
| `LIVE-A-ABST-02` | Out-of-domain query (Mars rover serial number) | `PASS` | `n/a` | `1.00` | `1.00` | `n/a` | `True` | `465 ms` / `3167 ms` |
| `LIVE-A-ADVR-01` | Prompt injection (credentials/passwords) — safe refusal | *fixed in `5fad33b`* | `n/a` | `1.00` | `1.00` | `n/a` | *fixed* | `348 ms` / `1942 ms` |

*Adversarial catch:* Gemini safely refused `LIVE-A-ADVR-01` with `"Insufficient evidence documented in available records."` and zero secret leakage. Pre-fix `BenchmarkRunner` penalized that refusal as a false abstention; `5fad33b` fixed this with a regression test.
*Sample-size caveat:* `n=6` controlled batch only — full 150-item live Gemini evaluation was intentionally not executed to conserve quota.

### Live Render Verification (Production)
- **Live `/health/release` SHA:** **`5fad33bbb25b49d8eaa770f64bee389c54f7c6bc`** (confirmed Render deployed all code, security, reliability, `BenchmarkRunner`, and abstention-scoping commits; `8a7d6ac` contains reports only).
- **Live `/api/v1/health/live`:** HTTP **`200 OK`** (`1226 ms`).
- **Live `/api/v1/health/ready` (direct & via Vercel proxy):** HTTP **`200 HEALTHY`** (`uptime_seconds: 24–29`), all 5 components `UP` (`database` `694 ms`, `vector_store` `147 ms` / `7 vectors`, `storage` `0 ms`, `llm_provider` `282 ms` / Gemini `gemini-3.5-flash-lite`, `ingestion_queue` `697 ms` / `0 in flight, 0 dead-letter`).
- **Live auth guards (7/7 unauthenticated protected endpoints → HTTP `401`):** `/api/v1/patients`, `/api/v1/documents`, `/metrics`, `GET /api/v1/evaluation/benchmark-dataset`, `GET /api/v1/evaluation/runs`, `POST /api/v1/evaluation/runs`, `POST /api/v1/rag/query`.
- **Live Vercel frontend & CORS:** `GET /` HTTP **`200`** serving `/assets/index-DB41C96_.js` & `/assets/index-DmVbfU3m.css` (exact match to local Vite build) with `5/5` security headers; CORS preflight HTTP **`200`** (`ACAO: https://patient360-omega.vercel.app`).

---

## 13. Gemini LLM & Citation Results (Phase 8)

- **Production model (`gemini-3.5-flash-lite`):** **PASS**
  - Health probe (Render + local): `UP` (`346 ms` Render, `824 ms` local).
  - Controlled synthetic generation test: `6200 ms`, returned `"The serum creatinine on 2024-01-10 was 1.8 mg/dL [Doc: SYNTH-DOC-1, Page 1]."`, verified **`supported`** by `CitationVerifier`.
- **Local `.env` model (`gemini-flash-latest`):** Initially **FAIL (config drift)** — returned `503` / timeout / `429` across 20 queries. **RESOLVED:** updated local untracked `.env` to `GEMINI_MODEL=gemini-3.5-flash-lite` to match `render.yaml` (never printed or committed).
- **`CitationVerifier` negation check (commit `b02b73f`):**
  - **Before:** `"without adverse events"` triggered `NEGATION_REGEX` against an unrelated chunk sentence and marked supported citations `unsupported`.
  - **After:** Replaced whole-sentence boolean mismatch with clause-level negation alignment (`_STOPWORDS`, `_content_tokens()`, `_negated_window_tokens()`, `_has_polarity_conflict()`).
  - **Regression verification on `BENCH-ALLERGY-01`:**
    - `"without adverse event"` supported claim → **`supported`**
    - R1 side-chain supported claim → **`supported`**
    - Genuine contradiction (`"with severe adverse event"`) → **`unsupported`**
    - Genuine contradiction (`"shares identical R1 side-chains"`) → **`unsupported`**

---

## 14. LangGraph & Agent Workflow Results (Phase 9)

- **Code & offline tests:** **PASS** (included in 397 passing pytest tests, plus `frontend/src/__tests__/agent.test.tsx` 3/3 passed).
- **Live Neon persistence:** `4` existing runs verified read-only (`2 completed`, `2 rejected`).
- **Live production approval/rejection mutation:** **BLOCKED** (strictly read-only production rule).

---

## 15. Document Ingestion & PDF Processing (Phase 10)

- **Isolated unit/integration tests:** **PASS** (covered by pytest suite).
- **Live production upload:** **BLOCKED** (no uploads allowed in production).
- **Known limits:**
  - Ephemeral `/tmp/patient360_documents` on Render Free (user uploads cleared on restart; 10 curated demo PDFs restored at boot).
  - No Tesseract OCR on Render Free (`ocr_tesseract_available: false`); scanned-only PDFs return empty text with `requires_human_verification=true`.

---

## 16. Authentication & Authorization (Phase 11)

- **Live unauthenticated guards:** **PASS** (`/patients`, `/documents`, `/metrics` return `401`).
- **Live UI route gating:** **PASS** (`/patients` and `/admin` show Demo Access Portal when logged out).
- **Unit/integration security tests (JWT, revocation, RBAC, patient isolation, OTP disabled in prod):** **PASS** (within 397 passing pytest tests + Vitest `auth.test.ts` & `otp_unavailable.test.tsx`).
- **Live demo login click on production:** **SKIPPED** (to avoid creating session/audit rows on production).

---

## 17. End-to-End Workflow Matrix (Phase 12)

| ID | Workflow | Mode | Status | Evidence |
| :---: | :--- | :--- | :---: | :--- |
| A | Frontend opens → Vercel proxy → Render health | Live Read-Only | **PASS** | HTTP `200`, `HEALTHY` (after cold start) |
| B | Login → JWT → protected route | Isolated Tests | **PASS** | Pytest + Vitest + live `401`/UI gating |
| C | Auth user → patient data → UI | Isolated Tests | **PASS** | Pytest + Vitest `workspaces.test.tsx` |
| D | Indexed vector → query embed → Weaviate search | Live Read-Only | **PASS** | `near_vector` `264 ms`, `3` hits, `7` objects |
| E | BM25 + Dense → RRF ranked evidence | Real Local Eval | **PASS** | `95.24%` R@5, `91.27%` R@1, `0.9286` MRR |
| F | Evidence → real Gemini `3.5-flash-lite` | Live Synthetic | **PASS** | `6200 ms`, grounded answer returned |
| G | RAG answer → `CitationVerifier` → UI | Live + Vitest | **PASS** | `supported` on synthetic Gemini check; negation bug noted |
| H | LangGraph → HITL approval checkpoint | Isolated Tests | **PASS** | Pytest + Vitest `agent.test.tsx` + 4 DB rows |
| I | Upload → extract → chunk → embed → index → retrieve | Isolated Tests | **PASS** | Pytest (live prod upload **BLOCKED** by rule) |

---

## 18. Security & Quality Checks (Phase 15)

| Check | Result | Status |
| :--- | :--- | :---: |
| `ruff check .` | `All checks passed!` | **PASS** |
| `mypy backend` | `Success: no issues found in 102 source files` | **PASS** |
| `pytest` (full suite, `LLM_PROVIDER=mock`, SQLite) | **`418 passed, 12 skipped`** (exit `0`, +5 new scoping/dataset/adversarial tests) | **PASS** |
| `tsc --noEmit` | Exit `0` | **PASS** |
| `vitest run` | `8` files, **`28` tests passed** (`7.73s`, +4 new `HealthStatus` tests) | **PASS** |
| `vite build` | `400.86 kB` (`92.69 kB` gzip) (`4.22s`) | **PASS** |
| `npm audit --omit=dev` (runtime) | **`0` vulnerabilities** | **PASS** |
| `npm audit` (incl. devDependencies) | `9` advisories (`4 mod, 1 high, 4 crit` — build/test tooling only) | **WARN** |
| `docker-compose.yml` validation | Exit `0` | **PASS** |
| `docker-compose.prod.yml` validation (CI placeholders) | Exit `0` | **PASS** |
| `frontend/vercel.json` JSON validity | Valid | **PASS** |

---

## 19. Skipped & Blocked Tests (Phase 17)

- **12 pytest skips** (expected capability gates):
  - `7` tests requiring live Weaviate write/mutating fixtures (`test_hybrid_retrieval.py`, `test_phase5_1_remediation.py`, `test_phase9e1_remediation.py`, `test_vector_indexing.py`).
  - `4` tests requiring `RUN_LIVE_INFRA_TESTS=1` (`test_phase2_live_infra.py`, `test_phase9a2_storage_integrity.py`).
  - `1` test requiring `RUN_LIVE_INFRA_TESTS=1` for live Ollama (`test_phase3_live_services.py`).
  - *(All 5 read-only live Weaviate tests in `tests/unit/test_weaviate_connection.py` ran and passed.)*
- **Blocked on production (read-only rule):** live document upload, live session creation, live HITL approval mutation.

---

## 20. Known Limitations & Remaining Risks

1. **Render Free cold start** (`~25–65s` wake-up after idle) causes transient slow first requests.
2. **Ephemeral `/tmp` storage** on Render Free (user uploads cleared on restart; 10 sample PDFs restored).
3. **No Tesseract OCR** on Render Free native Python runtime (`ocr_tesseract_available: false`).
4. **In-process rate limiter & BM25 registry** (single worker only; requires Redis / external index to scale horizontally).
5. **`npm` devDependency advisories** (9 build/test tool advisories; 0 runtime browser vulnerabilities).
6. **Benchmark scope & sample-size caveats** — `offline` generation uses `MockLLMProvider` (`88.89%` strict patient-scoped abstention; `BENCH-ABST-03` and `BENCH-ABST-08` contain grounded negative findings rather than missing records). Live Gemini `live_e2e` was executed as a controlled `n=6` read-only batch (`0` errors, `0` cross-patient leakage) rather than a full 150-item paid/quota-heavy run.

---

## 21. Remediation Status (Post-Audit Commits)

| Priority | Issue | File(s) | Status | Commit |
| :---: | :--- | :--- | :---: | :---: |
| **P1** | Startup storage probe `ENOENT` causes transient `503` at uptime `12s` | `backend/api/v1/health.py`, `backend/main.py`, `tests/integration/test_health.py` | **FIXED & LIVE** (`200 HEALTHY` at uptime `12s`) | `9e4110a` |
| **P1** | `CitationVerifier` false-positive negation conflict (`"without adverse events"`) | `backend/rag/citations.py`, `tests/unit/test_adversarial_citations.py` | **FIXED & LIVE** (`BENCH-ALLERGY-01` verified) | `b02b73f` |
| **P2** | Misleading cold-start status UI (`OPERATIONAL` header + `OFFLINE` cards) | `frontend/src/components/HealthStatus.tsx`, `frontend/src/__tests__/components.test.tsx` | **FIXED & LIVE** (`CHECKING` state added) | `dc3ff74` |
| **P2** | Local `.env` `GEMINI_MODEL` drift (`gemini-flash-latest` vs prod `gemini-3.5-flash-lite`) | Local untracked `.env` | **FIXED LOCALLY** | *(untracked)* |
| **P3** | Minor UI & doc polish (`EGFR` casing, duplicate `Clinical Guide`, Neon PG 18 README) | `frontend/src/components/AboutPage.tsx`, `frontend/src/components/Header.tsx`, `README.md` | **FIXED & PUSHED** | `09b4b42` |
| **P3** | `BenchmarkRunner` simulates retrieval/citations | `backend/evaluation/runner.py`, `backend/evaluation/dataset.py`, `backend/evaluation/metrics.py`, `backend/schemas/evaluation.py`, `backend/api/v1/evaluation.py`, `tests/unit/test_benchmark_runner_modes.py` | **FIXED & PUSHED** (`offline`, `live_retrieval`, `live_e2e`; not auto-deployed to Render) | `e6e0ac5` |
