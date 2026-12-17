# Patient360 — Phase 18 Post-Seed Verification Report

- **Timestamp:** 2026-12-17T14:20:10Z (19:50:10 IST) — re-verified post-E2E at `2026-12-17T14:39:40Z`
- **Scope:** Read-only SQL & Weaviate inspection confirming exact post-seed counts, isolation boundaries, vector dimensions, and zero duplicate/legacy rows.

## 1. Exact Neon PostgreSQL Counts & Associations

| Check | Expected | Observed (Post-Seed & Post-E2E) | Status |
| --- | ---: | ---: | --- |
| `users` count | 5 | **5** (`admin@`, `doctor@`, `hospital_admin@`, `nurse@`, `patient@`) | **PASS** |
| Legacy `reviewer@`/`researcher@`/`demo@` rows | 0 | **0** | **PASS** |
| `patients` count | 4 | **4** (`SYNTH-10001`..`SYNTH-10004`: Eleanor Vance, Marcus Thorne, Clara Oswald, Arthur Dent) | **PASS** |
| `user_patient_permissions` count | 17 | **17** (`4x4` for `admin`, `hospital_admin`, `doctor`, `nurse` + `1` for `patient` scoped strictly to `SYNTH-10001`) | **PASS** |
| `documents` (active) | 10 | **10** (`7` patient PDFs + `3` shared `research_paper` PDFs) | **PASS** |
| `document_chunks` | 10 | **10** (`3` research chunks have `metadata_json["patient_id"] = None`) | **PASS** |
| `clinical_events` | 7 | **7** (`4` flagged with `contradiction_flag=True` across `SYNTH-10001` & `SYNTH-10004`) | **PASS** |
| `research_studies` | 3 | **3** (`PMID`s `29151359`, `32865377`, `32970396`) | **PASS** |

## 2. Exact Weaviate Cloud `Patient360Chunks` Inspection

- `get_collection_stats()`: `{'collection_name': 'Patient360Chunks', 'status': 'UP', 'vectors_count': 7, 'indexed_vectors_count': 7, 'dimensions': 384, 'is_embedded': False}`
- `fetch_objects(limit=20, include_vector=True)` returned **7** objects (`dim=384` on all 7), matching only the 7 patient clinical records (`SYNTH-10001` [2], `SYNTH-10002` [2], `SYNTH-10003` [1], `SYNTH-10004` [2]).
- Confirmed the 3 research paper chunks remain SQL-only (`0` research vectors in Weaviate).
- Re-verified after Phase 7 upload/delete E2E tests: active Neon documents returned to `10` and Weaviate returned cleanly to `7 vectors`.
