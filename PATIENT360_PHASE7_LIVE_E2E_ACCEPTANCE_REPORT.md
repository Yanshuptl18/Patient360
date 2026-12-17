# Patient360 — Phase 7 Live E2E Acceptance Report

- **Timestamp:** 2026-12-17T14:39:31Z (20:09:31 IST)
- **Live Backend SHA:** `e006b0106ec542b28a109b7fad13fb4c587d5204` (`dep-dchv2v4nq2es73b3j7e0`)
- **Live Frontend URL:** `https://patient360-omega.vercel.app/` (bundle `/assets/index-Dtk-whW5.js`)

## 1. Issue Discovered & Fixed During Initial Phase 7 Run

- During initial Phase 7 execution (`a979871`), `POST /api/v1/rag/query` failed with `HTTP 503` (`LLM_PROVIDER_UNAVAILABLE` wrapping Gemini `HTTP 404`):
  `"This model models/gemini-2.5-flash-lite is no longer available to new users. Please update your code to use models/gemini-3.5-flash-lite..."`
- **Root Cause & Fix (`e006b01`):** Google deprecated `gemini-2.5-flash-lite` `:generateContent` for new keys even while `GET /v1beta/models/gemini-2.5-flash-lite` still returned `200`. Verified `gemini-3.5-flash-lite` returns `HTTP 200` on both `check_health()` and `:generateContent`, raised `GeminiLLMProvider` default `timeout_seconds` from `30.0s` to `45.0s`, updated `GEMINI_MODEL` across codebase/config/Render Dashboard, re-ran `ruff`/`mypy`/`397` pytest tests, pushed `e006b01`, and waited for Render `dep-dchv2v4nq2es73b3j7e0` (`Live`).

## 2. Live API E2E Acceptance Results (`phase7_live_acceptance.py`, `P7_EXIT=0`, `2m 20s`)

| Check | Result | Observed Evidence |
| --- | --- | --- |
| `/health/release` & `/api/v1/health/ready` | **PASS** | `200 HEALTHY` (`e006b01...`, `environment: "production"`, Neon `UP 698ms`, Weaviate `UP 146ms / 7 vectors`, Gemini `gemini-3.5-flash-lite` `UP 267ms`, Storage `UP`, Queue `UP`) |
| All 5 Demo Logins (`doctor`, `nurse`, `hospital_admin`, `patient`, `system_admin`) | **PASS** | `5/5` HTTP `200` with `ACAO: https://patient360-omega.vercel.app` |
| Patient Cohort & Curated PDF Download (`doctor`) | **PASS** | Listed `SYNTH-10001`..`SYNTH-10004`; downloaded Eleanor Vance restored PDF `200 OK` (`%PDF-`) |
| Real Gemini RAG + Citation Verification | **PASS** | Query `"What was Eleanor Vance's left ventricular ejection fraction in 2023 and 2024?"` -> `200`, `provider: gemini`, `is_abstention: False`, `2` verified citations citing `45%` (`2023`) and `35%` (`2024`) mapped strictly to Eleanor's document UUIDs |
| Timeline & Contradictions (`nurse`) | **PASS** | `TIMELINE_EVENTS: 2`, `FLAGGED_CONTRADICTIONS: 2` (`LVEF 45%` vs `35%`) |
| Research Studies & Matrix (`doctor`) | **PASS** | `3` RCTs (`32970396`, `32865377`, `29151359`), `POST /api/v1/research/compare` `200 OK` |
| Synthetic PDF Upload -> Ingest -> Vector Search -> Download -> Delete | **PASS** | Uploaded `Phase7_Live_Synthetic_Test.pdf` (`202`), ingested `1` chunk (`200`), searched `E2E-TOKEN-9942` (`3` hits), downloaded (`200 %PDF-`), deleted cleanly (`200/204`); final Weaviate vector count restored cleanly to `7 vectors` |
| Agent Workflow & HITL Reject + Approve | **PASS** | Started 2 live runs (`Check LVEF trend` -> rejected `'rejected'`; `Summarize cardio-oncology medications` -> approved `'completed'`) |
| Patient Role Isolation (`patient` IDOR check) | **PASS** | Sees only `SYNTH-10001`; foreign `SYNTH-10002` patient/docs/RAG all rejected with `403` |
| RBAC Boundaries (`nurse`, `hospital_admin`, `system_admin`) | **PASS** | `nurse` & `patient` `/auth/audit-logs` -> `403`; `hospital_admin` patients `4` & `/audit-logs` `200`; `system_admin` `/evaluation/runs` `200` & `/audit-logs` `200` |
| Logout & Token Revocation (`5/5` roles) | **PASS** | `POST /auth/logout` `200`; subsequent access (`/patients`) and refresh (`/auth/refresh`) both rejected `401` |

## 3. Live Chrome Browser Acceptance (`https://patient360-omega.vercel.app/`)

- Verified live in Chrome (`2026-12-17T14:33:08Z`):
  - Landing banner: `OPERATIONAL` (all 4 UI cards `OPERATIONAL`, `7 vectors` live).
  - Signed in as Doctor -> selected Eleanor Vance (`SYNTH-10001`) -> submitted `"What was Eleanor Vance LVEF in 2023 and 2024?"` -> `POST /api/v1/rag/query` `200` (`6695ms`), rendered `2023: 45%` / `2024: 35%` + `Supporting Document Evidence (2)` source cards with `Open Document at Source Page`.
  - Earlier verified `Medical History Timeline` (`Conflicting` LVEF flags) and `Biomedical Studies` (`DAPA-CKD`, `EMPEROR-Reduced`, `FLAURA`).
  - Signed out cleanly -> signed in as Patient (`Eleanor Vance SYNTH-10001`) -> confirmed `Isolated Personal Portal` (`My Medical Documents (2)`) with zero access to cohort patients -> signed out cleanly.
  - **Console Errors:** `0` | **Console Warnings:** `0` | **CORS Errors:** `0` (all `/api/v1/*` requests returned `200`).
