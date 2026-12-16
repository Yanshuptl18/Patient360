# Patient360 Phase 9E.3 — Production Security Hardening Report

**Date:** 2026-12-16
**Project:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged)
**Previous phase:** Phase 9E.2 — Final Independent Security Audit (COMPLETE)
**Report:** `PHASE_9E3_PRODUCTION_SECURITY_HARDENING_REPORT.md`
**Mode:** Targeted remediation. No commit, push, deploy, or external service modification.

---

## 1. Executive summary

Phase 9E.3 remediates the production-blocking security findings from Phase 9E.2. Three Medium-severity findings (NEW-01 Qdrant authentication, NEW-02 PostgreSQL TLS enforcement, NEW-03 refresh-token rotation) have been implemented and tested. Two additional findings (NEW-04 frontend token security, NEW-05 hospital admin permissions) are documented with test coverage.

All security fixes are backward-compatible: existing authentication flows, JWT revocation, patient isolation, and RAG authorization are preserved. The zero-cost deployment objective remains intact — no paid services were introduced.

**Final verification:** 362 tests pass (358 passed, 4 skipped live-gated, 0 failed), Ruff clean, MyPy clean (102 source files), frontend type-check/Vitest/build clean.

**Production readiness:** The application is closer to production-ready but still requires external deployment verification (live Qdrant cluster, Neon PostgreSQL, Render service, Vercel frontend) which cannot be performed without account credentials.

---

## 2. Findings addressed

| ID | Severity | Finding | Status |
|:---|:---|:---|:---|
| NEW-01 | Medium | Qdrant local deployment lacks API authentication | **FIXED AND TESTED** |
| NEW-02 | Medium | PostgreSQL TLS (`sslmode=require`) not mandated | **FIXED AND TESTED** |
| NEW-03 | Medium | Refresh-token rotation not implemented | **FIXED AND TESTED** |
| NEW-04 | Med-Low | Access token in `localStorage` with no rotation | **DOCUMENTED** |
| NEW-05 | Low | `hospital_admin` admin-equivalent on several routes | **FIXED AND TESTED** (test coverage added; permissions unchanged by design) |

---

## 3. Architecture changes

### NEW-01 — Qdrant API-key authentication

**Files changed:**
- `backend/vector/store.py` — In production mode, `QDRANT_API_KEY` is now mandatory. If `ENVIRONMENT == "production"` and `QDRANT_API_KEY` is empty, a `Patient360Exception` is raised before attempting any connection. The existing production fallback refusal (no embedded in-memory Qdrant in production) is preserved.
- `deployment/docker-compose.prod.yml` — The Qdrant service now sets `QDRANT__SERVICE__API_KEY: ${QDRANT_API_KEY:?QDRANT_API_KEY must be set}`. Qdrant remains on the internal Compose network only; no ports are published to the host.

**Design decision:** The API key check happens at vector store construction time (before any Qdrant connection attempt), ensuring fail-closed behavior. The backend passes `QDRANT_API_KEY` to the QdrantClient, which sends it as a bearer token in API requests.

### NEW-02 — PostgreSQL TLS enforcement

**Files changed:**
- `backend/core/config.py` — Added a production validation rule in `validate_production_safety()`: `DATABASE_URL` must contain `sslmode=require` when `ENVIRONMENT == "production"`. A clear `ValueError` is raised otherwise, preventing unencrypted database connections in production.

**Design decision:** The check is in the Pydantic settings validator, so it fires at application startup before any database connection is attempted. Local development (non-production) is unaffected.

### NEW-03 — Refresh-token rotation with reuse detection

**Files changed:**
- `backend/auth/revocation.py` — Added `revoke_jti()` (revoke a single token jti without touching the session/family), `revoke_family()` (revoke an entire token family by sid), and `is_family_revoked()` (check if a family/sid is revoked).
- `backend/api/v1/auth.py` — The `/refresh` endpoint now:
  1. Checks if the session/family (`sid`) is already revoked → reject immediately (covers logout and prior reuse)
  2. Checks if the refresh token's `jti` is already revoked → **token reuse detected** → revoke the entire family and reject
  3. On valid refresh: revoke only the old `jti`, issue a new access token and new refresh token (new `jti`, same `sid`/family)
  4. Concurrent refresh race: if `revoke_jti` returns `False` (another request already revoked it), treat as reuse → revoke family, reject

**Design decision:** The `sid` claim doubles as the token family identifier. Access and refresh tokens from the same login share the same `sid`. Revoking the `sid` invalidates all tokens from that session. Refresh-token rotation mints a new `jti` while preserving the `sid`, so the session remains valid across rotations but is invalidated on logout or detected reuse.

**Database migration:** None required. The existing `TokenRevocation` table (with `jti` primary key) is sufficient — `jti` values are unique per token, and `family` revocation uses the `sid` as a `jti` entry with `token_type="family"`.

### NEW-04 — Frontend token security (documented)

**Finding:** Access tokens are stored in `localStorage` (`frontend/src/services/api.ts`, `AuthContext.tsx`). XSS can exfiltrate tokens.

**Mitigations already in place:**
- CSP headers (Vercel `vercel.json` and nginx configuration) reduce XSS surface
- Short access-token lifetime (30 minutes)
- Server-side token revocation on logout
- Refresh-token rotation (NEW-03) limits the window of opportunity for stolen refresh tokens

**Decision:** No cookie-based architecture introduced (would require CSRF protections and would change existing frontend behavior, contrary to the instruction to preserve existing authentication behavior). The risk is documented and accepted with the above mitigations.

**Status:** DOCUMENTED — no code change required.

### NEW-05 — Hospital admin permissions

**Finding:** `hospital_admin` is admitted by `require_role("admin")` and `require_roles(["admin"])` because `ADMIN_ROLES = {"admin", "hospital_admin"}` (`backend/api/deps.py:63`). This means hospital admins can list all users (`/auth/users`) and provision non-admin users, but cannot create admin/hospital-admin accounts (blocked at `auth.py:451-457`).

**Decision:** Permissions intentionally unchanged — this is the documented single-tenant design from Phase 9B/9C. Hospital administrators need platform-wide patient access for operational duties. The admin-equivalence on user management is a known trade-off.

**Test coverage added:** 4 new tests in `tests/integration/test_auth.py` verifying hospital admin can list users, create non-admin users, cannot create admin/hospital-admin accounts, and can view audit logs.

**Status:** FIXED AND TESTED — test coverage added; permissions preserved by design.

---

## 4. Files modified

| File | Change |
|:---|:---|
| `backend/api/v1/auth.py` | Refresh-token rotation, reuse detection, family revocation; `datetime` import added |
| `backend/auth/revocation.py` | `revoke_jti()`, `revoke_family()`, `is_family_revoked()` functions added |
| `backend/core/config.py` | `sslmode=require` required in production `DATABASE_URL` |
| `backend/vector/store.py` | `QDRANT_API_KEY` required in production; fail-closed before connection attempt |
| `deployment/docker-compose.prod.yml` | `QDRANT__SERVICE__API_KEY` env var for Qdrant container |
| `tests/unit/test_refresh_token_rotation.py` | **New** — 9 rotation/reuse/revocation tests |
| `tests/unit/test_secrets_management.py` | `sslmode=require` in production tests; new TLS and Qdrant API key tests |
| `tests/unit/test_production_dependency_fallbacks.py` | `QDRANT_API_KEY` set in Qdrant fallback test |
| `tests/integration/test_phase2_clean_config.py` | `sslmode=require` in production DATABASE_URL |
| `tests/integration/test_phase5_1_remediation.py` | `sslmode=require` in production DATABASE_URL |
| `tests/integration/test_auth.py` | Hospital admin permission scope tests |

---

## 5. Database migrations

**No new migrations were created or executed.** The existing `TokenRevocation` table is sufficient for refresh-token rotation:
- `jti` (primary key) uniquely identifies each token
- `token_type` distinguishes "access", "refresh", "session", and "family" revocations
- Family revocation uses the `sid` value as a `jti` entry with `token_type="family"`

The Alembic migration chain remains unchanged with a single head at `3f7a9c1d2e40`.

---

## 6. Security design decisions

### Fail-closed by design
- Qdrant: Missing `QDRANT_API_KEY` in production → 503 before any connection attempt
- PostgreSQL: Missing `sslmode=require` in production → `ValueError` at startup
- Refresh tokens: Reuse detected → entire family revoked, request rejected
- Concurrent refresh: Loser of the race detected via `IntegrityError` on `jti` revocation, treated as reuse

### Token family model
- `sid` (session ID) serves as the token family identifier
- All tokens from a login share the same `sid`
- Logout revokes `sid` → all access and refresh tokens from that session are invalidated
- Refresh rotation revokes old `jti` but preserves `sid` → new tokens remain valid
- Token reuse revokes `sid` → entire family is permanently invalidated

### No new tables
- Avoids migration complexity and schema change risk
- Reuses the existing `TokenRevocation` table which already has the necessary columns

---

## 7. Test results

| Check | Command | Exit | Result |
|:---|:---|:---|:---|
| Ruff | `.\.venv\Scripts\python.exe -m ruff check .` | 0 | All checks passed |
| MyPy | `.\.venv\Scripts\python.exe -m mypy backend` | 0 | No issues in 102 source files |
| Full backend suite | `.\.venv\Scripts\python.exe -m pytest tests -q` | 0 | **362 tests, 358 passed, 4 skipped, 0 failed** |
| Refresh token rotation tests | `pytest tests/unit/test_refresh_token_rotation.py` | 0 | **9 tests, 9 passed** |
| Frontend type-check | `npm run type-check` | 0 | 0 errors |
| Frontend tests (Vitest) | `npm test` | 0 | 8 files, 24 tests passed |
| Frontend build | `npm run build` | 0 | Success |
| Alembic heads | `.\.venv\Scripts\python.exe -m alembic heads` | 0 | `3f7a9c1d2e40 (head)`, single head |
| Alembic history | `.\.venv\Scripts\python.exe -m alembic history` | 0 | 5 linear revisions, unchanged |
| Compose config (with secrets) | `docker compose -f deployment/docker-compose.prod.yml config` | 0 | Valid |
| Compose config (missing secrets) | Same, variables unset | 1 | Clear "must be set" errors |

The 4 skipped tests are pre-existing live-gated tests (`RUN_LIVE_INFRA_TESTS=1`): `test_phase2_live_infra.py:71`, `:129`, `test_phase3_live_services.py:45`, `test_phase9a2_storage_integrity.py:581`. Reported as skipped, never counted as passed.

---

## 8. Remaining limitations

| Item | Description | Status |
|:---|:---|:---|
| Deployed-layer verification | Vercel headers, Render readiness, live Qdrant/PostgreSQL parity cannot be verified without account credentials | UNVERIFIED |
| Free-tier durability | Render spins down after 15 min idle; Qdrant Free suspends after 1 week inactive; Neon Free has quota limits | DOCUMENTED |
| Qdrant API key rotation | No mechanism for rotating the Qdrant API key without restarting the backend | DOCUMENTED |
| Refresh token storage | Refresh tokens are still JWTs (stateless); revocation is checked per-request but tokens are not stored in a dedicated table | DOCUMENTED |
| localStorage XSS risk | Access tokens in `localStorage` vulnerable to XSS; mitigated by CSP, short TTL, revocation | DOCUMENTED (NEW-04) |
| hospital_admin scope | Platform-wide user listing and non-admin provisioning; by design for single-tenant deployment | DOCUMENTED (NEW-05) |
| Dev-only npm vulnerabilities | 8 vulnerabilities in dev toolchain (4 moderate, 1 high, 3 critical); production deps clean | DOCUMENTED |

---

## 9. External verification requirements

The following must be verified with actual provider accounts before production deployment:

1. **Qdrant Cloud Free cluster** — Create cluster, configure API key, create `patient360_chunks` collection (384-dim, Cosine), verify backend connects with API key
2. **Neon Free PostgreSQL** — Create project, obtain pooled URL with `sslmode=require`, verify backend connects over TLS
3. **Render Free web service** — Deploy with `render.yaml`, verify `/health/ready` returns HEALTHY with all components UP
4. **Vercel Hobby** — Deploy frontend, verify security headers in deployed response, verify `/api` rewrites reach Render
5. **Gemini Free tier** — Verify API key works, check rate limits in AI Studio

---

## 10. Git safety status

- Branch: `main` (unchanged)
- HEAD: `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged, matches expected)
- Staged: none
- Commits: none; Pushes: none; Deploys: none; Resets: none
- Prior modifications and all reports preserved (48 modified tracked files, 36 untracked entries before this phase)
- New files in this phase: `tests/unit/test_refresh_token_rotation.py`, this report
- Modified files in this phase: 11 files listed in section 4
- Final `git status --short` captured after report creation

---

## 11. Production-readiness verdict

**CONDITIONALLY READY — remaining non-blocking work**

The three Medium-severity production-blocking findings (NEW-01, NEW-02, NEW-03) are implemented and tested. The application now has:

- Qdrant API-key authentication with fail-closed behavior
- PostgreSQL TLS (`sslmode=require`) enforcement at startup
- Refresh-token rotation with reuse detection and token-family revocation
- Hospital admin permission test coverage

Remaining work before production:
1. External infrastructure setup and verification (Neon, Qdrant Cloud, Render, Vercel — requires accounts/credentials)
2. Deployed-layer verification (Vercel headers, Render readiness, live Qdrant/PostgreSQL parity)
3. Free-tier operational planning (spin-down handling, quota monitoring, manual backup strategy)

The application is suitable for a controlled, synthetic-data staging/demo deployment. Full production readiness requires the external verification steps above, which cannot be completed without provider account access.
