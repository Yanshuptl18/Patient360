# Patient360 — Phase 18 Gemini Investigation Report

- **Timestamp:** 2026-12-17T14:11:55Z (19:41:55 IST)
- **Git Code Commit Verified Live:** `6347c2a1765342b4983e19062cd2410b1c311a09`

## Investigation Summary

1. **Prior HTTP 401 Root Cause Confirmed:**
   - Audited `backend/rag/llm.py` (`GeminiLLMProvider`, `get_llm_provider`), `backend/core/config.py`, and live Render telemetry.
   - `GeminiLLMProvider` sends the `x-goog-api-key` header (never `?key=` URL query params) to `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite` (`check_health()`) and `:generateContent` (`generate_answer()`).
   - No bug existed in endpoint URL, header auth, request payload, or model identifier (`gemini-2.5-flash-lite`). After the user updated `GEMINI_API_KEY`, BOTH live Render `/api/v1/health/ready` (`llm_provider: UP, 200-212ms`) and local `GeminiLLMProvider(model_name="gemini-2.5-flash-lite").check_health()` (`(True, 615, 'Gemini (gemini-2.5-flash-lite) online')`) immediately passed without touching any credentials.

2. **Resilience Bugs Discovered & Fixed (`backend/rag/llm.py`):**
   - **Bug:** `GeminiLLMProvider.__init__` only called `.strip()` (not stripping accidental single/double quotes copied into dashboards), and `generate_answer()` called `res.json().get(...)` directly on HTTP `400/401/403/404` responses without catching non-JSON proxy/CDN responses (`JSONDecodeError`) or running `sanitize_text()`.
   - **Fix:** Added quote stripping `.strip().strip('"').strip("'").strip()` in `__init__` and a shared `_extract_error_message()` helper + `sanitize_text()` across `400/401/403/404` and `check_health()`.
   - **Regression Test (`tests/unit/test_llm_providers.py`):** Added `test_gemini_provider_trims_quotes_and_handles_non_json_error_responses` (verified passing via mocked `httpx.Response`).

## Verification Status & Pending Actions

- **Verified Live:** `GET https://patient360-0uy1.onrender.com/api/v1/health/ready` -> `llm_provider: UP`, `"Gemini (gemini-2.5-flash-lite) online"`, `212ms` (`2026-12-17T14:11:53Z`). No silent mock fallback in production (`ALLOW_MOCK_IN_PRODUCTION=False`, `LLM_FALLBACK_TO_MOCK=False`).
- **Pending Live Token-Generation Test (Phase 7):** Live `:generateContent` RAG query against `gemini-2.5-flash-lite` on Render awaits user approval to seed synthetic demo patient records & documents in Neon + Weaviate.
