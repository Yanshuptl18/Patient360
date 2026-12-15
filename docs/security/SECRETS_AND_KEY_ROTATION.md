# Patient360 — Secrets & Cryptographic Key Rotation Protocol

## 1. Overview
This specification describes the secret management architecture, cryptographic key requirements, and zero-downtime key rotation protocol for Patient360.

---

## 2. Cryptographic Key Requirements

All production secrets must adhere to the following standards:
1. **Minimum Entropy**: Secrets must have at least 256 bits of cryptographic entropy (minimum 32 bytes / 64 hex characters).
2. **Prohibited Values**: Insecure defaults containing `insecure`, `development`, `default`, `test`, or `patient360_development` are blocked by Pydantic model validation at application startup when `ENVIRONMENT=production`.
3. **Storage Security**: Secrets must never be committed to source control or embedded into Docker images.

### Key Generation Command
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```
Or via OpenSSL:
```bash
openssl rand -hex 32
```

---

## 3. Zero-Downtime JWT Secret Rotation Protocol

To rotate the JWT signing key without terminating active clinician sessions:

### Step 1: Pre-Rotation Window (Dual-Key Support)
1. Generate a new secret: `NEW_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")`.
2. Configure the application with:
   - `SECRET_KEY`: `<NEW_SECRET_KEY>` (used for issuing new tokens).
   - `JWT_PREVIOUS_SECRET_KEY`: `<OLD_SECRET_KEY>` (used to accept existing valid tokens during the 30-minute transition window).
3. Deploy the application service.

### Step 2: Post-Rotation Cleanup
1. Allow at least `ACCESS_TOKEN_EXPIRE_MINUTES` (30 minutes) for all old access tokens to naturally expire.
2. Remove `JWT_PREVIOUS_SECRET_KEY` from environment variables.
3. Redeploy the application. All sessions are now signed with and verified by the new key.

---

## 4. Cloud Secret Provider Integration

### Production secret storage
Production secrets are configured in the Render service environment and read by the backend process. Do not place secret values in source control, frontend build variables, or logs. Local development uses an untracked `.env` file.

### Render / Vercel
On cloud platforms such as Render and Vercel:
- Set `SECRET_KEY` directly in the Dashboard Environment Variables.
- Enable Environment Variable encryption.
- Ensure `ENVIRONMENT=production`.
