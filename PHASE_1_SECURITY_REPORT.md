# Patient360 — Phase 1 Security & Authentication Hardening Report

**Date:** 2026-12-16  
**Project Root:** `E:\project\Patient360`  
**Branch:** `fix-workspaces-test` (no Git history modified, no pushes or deploys performed)

---

## 1. Vulnerabilities Discovered

1. **[CRITICAL] Unconditional OTP Exposure in HTTP Response (`/api/v1/auth/otp/request`):**  
   `request_otp` returned `dev_otp=code` in every environment, including `ENVIRONMENT=production`.
2. **[CRITICAL] Arbitrary Privilege Escalation via Public OTP Registration (`/api/v1/auth/otp/request`, `/api/v1/auth/otp/verify`):**  
   `verify_otp` auto-provisioned unknown emails with any caller-supplied `role` (`admin`, `hospital_admin`, `demo`, etc.). Combined with #1, any unauthenticated client could mint an `admin` JWT in two requests.
3. **[CRITICAL] Unguarded Public Demo Seeding Endpoint (`/api/v1/auth/seed-demo-users`):**  
   Exposed without `DEMO_MODE` or `is_production` checks, allowing anyone to seed `admin@patient360.org` and other personas with hardcoded `Patient360Secure!` credentials.
4. **[HIGH] Weak OTP PRNG, Attempt-Limit Off-by-One, & Missing Rate Limiting:**  
   OTP generation used `random.randint` instead of `secrets`; the 5-attempt check happened before incrementing `attempts` (leaving exhausted sessions in memory until a 6th request); `/otp/request` had no rate limiting.
5. **[HIGH] JWT Secret Mismatch (`JWT_SECRET_KEY` vs `SECRET_KEY`):**  
   `Settings.validate_production_safety()` validated `self.JWT_SECRET_KEY or self.SECRET_KEY`, whereas `backend/core/security.py` signed and verified tokens exclusively with `settings.SECRET_KEY`.

---

## 2. Root Cause

- Development convenience features (`dev_otp`, one-click demo seeding, open role selection during OTP onboarding) were implemented without environment or `DEMO_MODE` guards on the backend API routes.
- `Settings` introduced `JWT_SECRET_KEY` as an override for `SECRET_KEY`, but `backend/core/security.py` was not updated to read the unified property.

---

## 3. Files Modified & Added

- **Modified:**
  - `backend/core/config.py`
  - `backend/core/security.py`
  - `backend/api/v1/auth.py`
  - `backend/auth/service.py`
- **Added:**
  - `tests/integration/test_phase1_security.py`
- **Unmodified:** All frontend source files, database schemas/migrations, and deployment configurations were left untouched.

---

## 4. Exact Security Changes

1. **`backend/core/config.py`:**
   - Added `EXPOSE_DEV_OTP: bool = False` to `Settings`.
   - Updated `validate_production_safety()` to reject `EXPOSE_DEV_OTP=True` when `ENVIRONMENT == "production"`.
   - Added `Settings.jwt_signing_secret` property returning `self.JWT_SECRET_KEY or self.SECRET_KEY`.
2. **`backend/core/security.py`:**
   - Updated `create_access_token()`, `create_refresh_token()`, and `decode_token()` to use `settings.jwt_signing_secret`.
3. **`backend/api/v1/auth.py`:**
   - Replaced `random` with `secrets.randbelow` (for 6-digit OTPs), `secrets.compare_digest` (for constant-time OTP comparison), and `secrets.token_urlsafe(24)` (for auto-provisioned account passwords).
   - Added `_should_expose_dev_otp()` so `dev_otp` is **always `None` in production**, and only returned in explicit local dev/test configurations (`EXPOSE_DEV_OTP`, `is_testing`, or `development` + `DEBUG` + `DEMO_MODE`).
   - Added per-email sliding-window rate limiting on `/otp/request` (`OTP_RATE_LIMIT_MAX_REQUESTS = 5` per `300s`, returning `429 RATE_LIMITED` and logging `OTP_RATE_LIMITED` audit events).
   - Fixed 5-attempt lockout in `/otp/verify` so the 5th failed attempt immediately evicts the OTP session, and popped `OTP_REGISTRY[email]` before user provisioning to prevent OTP reuse.
   - Restricted public OTP registration to `PUBLIC_REGISTRATION_ROLES = {RoleEnum.REVIEWER, RoleEnum.RESEARCHER, RoleEnum.PATIENT}` on both `/otp/request` and `/otp/verify` (rejecting `admin`, `hospital_admin`, `demo`, etc. with `403 FORBIDDEN`).
   - Gated `/seed-demo-users`, `/demo-roles`, and `/demo-login` behind `not settings.is_production and settings.DEMO_MODE`.
4. **`backend/auth/service.py`:**
   - Added defense-in-depth `if settings.is_production or not settings.DEMO_MODE: raise AuthorizationError(...)` guards inside `seed_default_users()` and `ensure_demo_user_and_permissions()`.

---

## 5. Tests Added

Added 10 security regression tests in `tests/integration/test_phase1_security.py`:
- `test_otp_never_exposes_code_in_production`
- `test_otp_expiry_invalid_attempts_and_reuse_prevention`
- `test_otp_request_rate_limiting`
- `test_public_otp_registration_blocks_privileged_roles[admin|hospital_admin|demo]` (3 parametrized cases)
- `test_privileged_endpoints_reject_non_admin_roles`
- `test_demo_endpoints_disabled_in_production`
- `test_jwt_uses_jwt_secret_key_when_configured`
- `test_production_settings_reject_expose_dev_otp_and_weak_secrets`

---

## 6. Verification & Test Results

| Check | Command | Result |
| :--- | :--- | :--- |
| **Backend Ruff** | `.venv\Scripts\python.exe -m ruff check backend tests` | `All checks passed!` |
| **Backend MyPy** | `.venv\Scripts\python.exe -m mypy backend` | `Success: no issues found in 97 source files` |
| **Phase 1 Security Tests** | `.venv\Scripts\python.exe -m pytest tests/integration/test_phase1_security.py -v` | `10 passed in 2.34s` |
| **Complete Backend Pytest** | `.venv\Scripts\python.exe -m pytest --tb=short` | `228 passed, 1 warning in 18.75s` (0 failed, 0 skipped) |
| **Frontend Auth Tests** | `npm run test -- src/__tests__/auth.test.ts` (in `frontend/`) | `1 passed (3 tests)` |

---

## 7. Remaining Risks

1. **In-memory OTP & Rate-Limit State:** `OTP_REGISTRY` and `OTP_RATE_LIMITS` are process-local dicts; multi-worker deployments or server restarts reset active OTPs and rate-limit windows (adequate for single-worker Render free tier, but Redis/DB backing is recommended if scaling horizontally).
2. **Email Delivery Adapter:** Production OTP currently has no SMTP/email provider configured; `dev_otp` is suppressed (`None`) in production, so production users should authenticate via `/auth/login` or have an email provider integrated before enabling OTP in production.
3. **Frontend `LoginModal.tsx` UI:** Still presents an `'admin'` option in its local state/UI (left untouched per Phase 1 restrictions); backend now rejects it with `403 FORBIDDEN`, and the UI option should be removed in Phase 4.
4. **Test Environment Scope:** Backend pytest runs against SQLite + in-memory Qdrant + `MockLLMProvider` (to be addressed in Phases 2–3).

---

## 8. Confirmation of Legitimate Auth Workflows

All existing integration tests in `tests/integration/test_auth.py` (credential login, audit logging, `/me`, token refresh, admin user listing/creation, and dev/test demo-role & demo-login flows) and `tests/unit/test_security.py` pass without modification.

---

*Stopped after Phase 1. Awaiting user review before beginning Phase 2.*
