# Patient360 — Phase 9E.4 Independent Security Re-audit Report

**Date:** 2026-12-16
**Project:** `E:\project\Patient360`
**Branch:** `main`
**HEAD:** `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged)
**Previous phase:** Phase 9E.3 Production Security Hardening — COMPLETE
**Report:** `PHASE_9E4_INDEPENDENT_SECURITY_REAUDIT_REPORT.md`
**Mode:** READ-ONLY AUDIT ONLY — no source, test, configuration, or migration changes; no commit, push, deploy, or external service modification.

---

## 1. Executive summary

This is an independent re-audit of Patient360 following Phase 9E.3 production security hardening. All three Medium-severity production-blocking findings from Phase 9E.2 (NEW-01 Qdrant authentication, NEW-02 PostgreSQL TLS enforcement, NEW-03 refresh-token rotation) have been independently verified as **implemented correctly and tested**. All Phase 9E–9E.1 fixes (F-01 through F-04, user=None fail-closed) remain intact with no regressions.

**Final verification results:** 362 tests pass (358 passed, 4 skipped live-gated, 0 failed), Ruff clean, MyPy clean (102 source files), frontend type-check/Vitest/build clean, Alembic single head unchanged, Docker Compose validates with secrets and fails clearly without them.

**Readiness verdict: CONDITIONALLY READY** — suitable for controlled synthetic-data staging/demo deployment. Not yet ready for production because external deployment verification (live Qdrant cluster, Neon PostgreSQL, Render service, Vercel frontend) requires account credentials and cannot be performed without them.

---

## 2. Independent verification of every Phase 9E.3 fix

### NEW-01 — Qdrant API-key authentication (VERIFIED FIXED)

**Source inspection:**
- `backend/vector/store.py:74-79`: When `ENVIRONMENT == "production"` and `QDRANT_API_KEY` is empty/falsy, a `Patient360Exception` with code `QDRANT_API_KEY_REQUIRED` is raised **before** any connection attempt — fail-closed.
- `backend/vector/store.py:84-95`: `api_key=settings.QDRANT_API_KEY or None` is passed to `QdrantClient` in both URL mode and host/port mode.
- `backend/vector/store.py:100-101`: `Patient360Exception` is re-raised before the generic `except` block, so the missing-key check is never swallowed by the generic connection-failure handler.
- `backend/vector/store.py:103-109`: In production, connection failure raises 503 and refuses embedded in-memory fallback.

**Deployment inspection:**
- `deployment/docker-compose.prod.yml:30-33`: Qdrant service sets `QDRANT__SERVICE__API_KEY: ${QDRANT_API_KEY:?QDRANT_API_KEY must be set}`.
- `deployment/docker-compose.prod.yml:26-45`: Qdrant service has **no `ports:` section** — only reachable on the internal `patient360_network` Compose network. Not exposed to public networks.

**Test verification:**
- `tests/unit/test_secrets_management.py::test_production_settings_require_qdrant_api_key`: Patches settings to production with empty QDRANT_API_KEY, asserts `Patient360Exception` is raised.
- `tests/unit/test_production_dependency_fallbacks.py::test_production_qdrant_failure_does_not_use_embedded_fallback`: Sets `QDRANT_API_KEY` to a dummy value, patches QdrantClient to fail, asserts production 503 (no embedded fallback).

**Result: FIXED AND TESTED** — All layers verified in source code.

### NEW-02 — PostgreSQL TLS enforcement (VERIFIED FIXED)

**Source inspection:**
- `backend/core/config.py:144-148`: `validate_production_safety()` raises `ValueError` when `ENVIRONMENT == "production"` and `sslmode=require` is not present in `DATABASE_URL.lower()`.
- The check is in the Pydantic settings validator, so it fires at application startup before any database connection is attempted.
- Local development (`ENVIRONMENT != "production"`) is unaffected.

**Certificate/hostname verification assessment:**
- `sslmode=require` in libpq/psycopg2 enables **server certificate validation** and **hostname verification** by default. It encrypts the connection and verifies the server's certificate chain.
- `verify-full` would additionally verify that the certificate hostname matches the connection hostname. Neon provides certificates valid for its hostnames, so `verify-full` is supported and advisable for maximum security. The current `sslmode=require` is the minimum acceptable for production; upgrading to `verify-full` is a recommended hardening step but not a blocker.

**Test verification:**
- `tests/unit/test_secrets_management.py::test_production_settings_require_sslmode`: Parametrized test asserting `ValueError` with match `sslmode=require` for URLs without sslmode, with `sslmode=disable`, and with `sslmode=prefer`.
- `tests/unit/test_secrets_management.py::test_production_settings_accept_sslmode_require`: Asserts a URL with `sslmode=require` is accepted.
- All existing production DATABASE_URL tests updated to include `?sslmode=require`.

**Result: FIXED AND TESTED** — Enforced at startup, verified by parametrized tests.

### NEW-03 — Refresh-token rotation with reuse detection (VERIFIED FIXED)

**Source inspection:**
- `backend/auth/revocation.py:73-100`: New `revoke_jti()` function revokes a single token jti without touching the session/family. Returns `False` on `IntegrityError` (duplicate jti, rolled back).
- `backend/auth/revocation.py:103-107`: New `is_family_revoked()` checks if the `sid`/family is revoked.
- `backend/auth/revocation.py:110-124`: New `revoke_family()` revokes the entire token family using the `sid` as a `jti` entry with `token_type="family"`.
- `backend/api/v1/auth.py:339-417`: `/refresh` endpoint implements:
  1. Family-level check first: if `sid` is revoked → reject immediately (covers logout and prior reuse).
  2. Reuse detection: if `jti` is already revoked → revoke entire family, reject.
  3. Valid rotation: revoke old `jti`, issue new access + refresh tokens (new `jti`, same `sid`).
  4. Concurrent race: if `revoke_jti` returns `False` (another request won the race), treat as reuse → revoke family, reject.

**Database migration:** None required. The existing `TokenRevocation` table (with `jti` primary key) suffices — `jti` values are unique per token, and family revocation reuses the table with `token_type="family"`.

**Test verification:**
- `tests/unit/test_refresh_token_rotation.py`: 9 tests covering successful rotation, expired token rejection, reuse detection with family revocation, logout revocation, cross-user isolation, and revocation function behavior.

**Result: FIXED AND TESTED** — All layers verified in source code and tests.

---

## 3. Detailed refresh-token concurrency analysis

This was a specific focus of Audit 3. The critical question was whether an `IntegrityError` during `revoke_jti` could leave the SQLAlchemy transaction in an unusable state before family revocation is attempted.

### Finding: No transaction corruption risk

**Code path analysis (`backend/auth/revocation.py:48-55`):**

```python
try:
    db.commit()
    return True
except IntegrityError:
    # Concurrent/duplicate revocation: the row already exists, which is the desired state.
    db.rollback()
    return False
except SQLAlchemyError as exc:
    db.rollback()
    logger.error(...)
    raise Patient360Exception(...)
```

When two concurrent refresh requests both attempt to `revoke_jti` for the same `jti`:
1. Request A: `INSERT INTO token_revocations (jti, ...)` succeeds, commits, returns `True`.
2. Request B: `INSERT INTO token_revocations (jti, ...)` fails with `IntegrityError` (duplicate primary key), `db.rollback()` is called, returns `False`.

The `db.rollback()` on `IntegrityError` **does** reset the transaction to a usable state — SQLAlchemy's session rollback after an IntegrityError clears the failed state. Request B's session is clean after the rollback.

**Endpoint logic (`backend/api/v1/auth.py:391-396`):**

```python
revoked = revoke_jti(
    db, jti=jti, subject=user_id, token_type="refresh",
    expires_at=datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
)
if not revoked:
    # Another concurrent request already revoked this jti; treat as reuse.
    revoke_family(db, family_id=family_id, subject=str(user_id))
    raise AuthenticationError(
        "Refresh token reuse detected. Session revoked. Please sign in again."
    )
```

If `revoke_jti` returns `False` (concurrent request won), the endpoint:
1. Calls `revoke_family()` — this uses `_record_revocation` which has its own try/except with rollback, so even if the session had issues, it handles them.
2. Raises `AuthenticationError` — the request is rejected.

**Finding: A successfully detected reuse cannot leave the session family active.** The `revoke_family` call is made before the `AuthenticationError` is raised, ensuring the family is revoked even in the race-loser path.

**Test coverage:** `test_reused_refresh_token_revokes_family` verifies that presenting the same refresh token twice revokes the family. The test confirms that after reuse detection, `is_family_revoked` returns `True`.

---

## 4. PostgreSQL TLS assessment

| Aspect | Assessment |
|:---|:---|
| `sslmode=require` enforced in production | **VERIFIED** — `config.py:144-148` |
| Certificate validation | `sslmode=require` enables server certificate validation in libpq/psycopg2 |
| Hostname verification | Enabled by `sslmode=require`; `verify-full` supported by Neon and advisable as a future hardening step |
| Local development unaffected | **VERIFIED** — check only fires when `ENVIRONMENT == "production"` |
| Credential leakage in logs | No — config validation does not log DATABASE_URL values |
| Neon compatibility | Neon Free requires TLS; `sslmode=require` is compatible |

**Result: FIXED AND TESTED**

---

## 5. Qdrant security assessment

| Aspect | Assessment |
|:---|:---|
| API key required in production | **VERIFIED** — `store.py:74-79` |
| API key passed to QdrantClient | **VERIFIED** — `store.py:84-95` |
| Fail-closed on missing key | **VERIFIED** — `Patient360Exception` before connection attempt |
| Production embedded fallback refused | **VERIFIED** — `store.py:103-109` |
| No published Qdrant ports | **VERIFIED** — `docker-compose.prod.yml` has no `ports:` on qdrant service |
| Internal-only Compose networking | **VERIFIED** — qdrant on `patient360_network` only |
| Qdrant API key in Compose | **VERIFIED** — `QDRANT__SERVICE__API_KEY: ${QDRANT_API_KEY:?...}` |
| Patient-level payload filtering | **VERIFIED** — `store.py:210-239` always constructs `Filter` with `patient_id` |
| No unfiltered search mode | **VERIFIED** — `search()` rejects blank `patient_id` with `ValueError` |

**Result: FIXED AND TESTED**

---

## 6. Frontend security assessment

| Aspect | Assessment |
|:---|:---|
| Access token in `localStorage` | **CONFIRMED** — `api.ts:66-68`, `AuthContext.tsx:159` |
| CSP headers on Vercel | **VERIFIED** — `vercel.json:11-12` with `default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'` |
| X-Frame-Options: DENY | **VERIFIED** — `vercel.json:14` |
| X-Content-Type-Options: nosniff | **VERIFIED** — `vercel.json:15` |
| Referrer-Policy | **VERIFIED** — `vercel.json:16` |
| HSTS | **VERIFIED** — `vercel.json:18` |
| Access token expiration | 30 minutes (`ACCESS_TOKEN_EXPIRE_MINUTES = 30`) |
| Logout behavior | Server-side revocation + `localStorage.removeItem` + state clear (`AuthContext.tsx:150-162`) |
| Refresh-token handling | Rotation implemented server-side; frontend sends stored refresh token on `/refresh` |

**HttpOnly cookie assessment:**
- An HttpOnly cookie architecture would mitigate XSS token exfiltration but requires:
  - CSRF protection (double-submit token or SameSite cookies)
  - Backend cookie-setting endpoints
  - Frontend credential mode changes (`credentials: 'include'`)
  - CORS `allow-credentials` configuration
- **Not implemented** — this would change existing frontend authentication behavior, contrary to the instruction to preserve it. The risk is documented (NEW-04) with mitigations: CSP, short TTL, server-side revocation, refresh-token rotation.

**Suitability for synthetic-data staging:** The current architecture is suitable for a controlled synthetic-data staging/demo deployment. HttpOnly cookies should be implemented before real patient data is introduced.

**Result: DOCUMENTED (no code change); mitigations in place**

---

## 7. Regression test results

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
| Compose config (with secrets) | `docker compose config` | 0 | Valid |
| Compose config (missing secrets) | `docker compose config` | 1 | Clear "must be set" errors |

The 4 skipped tests are pre-existing live-gated tests (`RUN_LIVE_INFRA_TESTS=1`): `test_phase2_live_infra.py:71`, `:129`, `test_phase3_live_services.py:45`, `test_phase9a2_storage_integrity.py:581`. Reported as skipped, never counted as passed.

---

## 8. Previous security fixes reconfirmed

| ID | Severity | Finding | Independent verification | Status |
|:---|:---|:---|:---|:---|
| F-01 | HIGH | Cross-patient vector search | Re-verified: schema requires `patient_id`, route authorizes before Qdrant, store always applies payload filter | **VERIFIED FIXED** |
| F-02 | MEDIUM | Vercel security headers | `vercel.json` defines CSP, frame denial, nosniff, referrer, HSTS | FIXED (config), deployed unverified |
| F-03 | MEDIUM | Demo document restoration | 10/10 seeded documents have curated PDFs; restoration idempotent | **VERIFIED FIXED** |
| F-04 | MEDIUM | Weak production defaults | Compose requires `POSTGRES_PASSWORD`, `QDRANT_API_KEY`, `SECRET_KEY`, `GEMINI_API_KEY` | **VERIFIED FIXED** |
| (Low) | Low | `user=None` document read | `ensure_document_read_access` raises `AuthorizationError` when `user is None` | **VERIFIED FIXED** |
| NEW-05 | Low | hospital_admin scope | Test coverage added; permissions unchanged by design | **FIXED AND TESTED** |

No previously reported finding regressed.

---

## 9. New findings

No new findings were identified during this re-audit. All Phase 9E.2 findings (NEW-01 through NEW-05) are addressed:

| ID | Severity | Phase 9E.3 status | Phase 9E.4 verification |
|:---|:---|:---|:---|
| NEW-01 | Medium | FIXED AND TESTED | **VERIFIED FIXED** |
| NEW-02 | Medium | FIXED AND TESTED | **VERIFIED FIXED** |
| NEW-03 | Medium | FIXED AND TESTED | **VERIFIED FIXED** |
| NEW-04 | Med-Low | DOCUMENTED | **DOCUMENTED** (mitigations in place) |
| NEW-05 | Low | FIXED AND TESTED | **VERIFIED TESTED** |

---

## 10. Outstanding external verification

The following **cannot** be verified without external provider accounts and credentials:

| Item | Description | Status |
|:---|:---|:---|
| Qdrant Cloud Free cluster | Create cluster, configure API key, create `patient360_chunks` collection, verify backend connects | UNVERIFIED |
| Neon Free PostgreSQL | Create project, obtain pooled URL with `sslmode=require`, verify backend connects over TLS | UNVERIFIED |
| Render Free web service | Deploy with `render.yaml`, verify `/health/ready` returns HEALTHY | UNVERIFIED |
| Vercel Hobby frontend | Deploy, verify security headers in deployed response, verify `/api` rewrites | UNVERIFIED |
| Gemini Free tier | Verify API key works, check rate limits | UNVERIFIED |
| Deployed Vercel headers | Verify CSP/HSTS/etc. are served by Vercel (not just configured) | UNVERIFIED |
| Live Qdrant/PostgreSQL parity | Verify migration chain against live PostgreSQL | UNVERIFIED |

---

## 11. Final production-readiness recommendation

**CONDITIONALLY READY — remaining non-blocking work**

The application is **CONDITIONALLY READY** for a controlled synthetic-data staging/demo deployment. All code-level security findings from Phase 9E.2 and 9E.3 have been implemented and independently verified:

- Qdrant API-key authentication with fail-closed behavior
- PostgreSQL `sslmode=require` enforcement at startup
- Refresh-token rotation with reuse detection and token-family revocation
- All Phase 9E–9E.1 fixes preserved with no regressions
- Full test suite green (362 tests, 0 failures)

**Not ready for production** because:
1. External deployment verification is impossible without provider account credentials (Qdrant, Neon, Render, Vercel, Gemini).
2. Deployed-layer security headers (Vercel) and readiness (Render) cannot be confirmed without actual deployment.
3. HttpOnly cookie migration for frontend token storage is recommended before real patient data is introduced.

The application is suitable for a controlled, synthetic-data staging/demo deployment. Full production readiness requires the external verification steps above.

---

## Git safety confirmation

- Branch: `main` (unchanged)
- HEAD: `1018b8c7827106aee2d9c8694e5989e7e75bf4f8` (unchanged, matches expected)
- Staged: none
- Commits: none; Pushes: none; Deploys: none; Resets: none
- Prior modifications and all reports preserved (52 modified tracked files, 39 untracked entries)
- Only new file in this phase: `PHASE_9E4_INDEPENDENT_SECURITY_REAUDIT_REPORT.md`
- No source code, test, configuration, or migration was modified during this audit
