# Security & Key Rotation

Short guide for keeping Patient360 secrets safe.

## Key Rules

- Use at least **32 random bytes** (64 hex characters) for production secrets.
- Weak or default names (`insecure`, `default`, `development`, `test`, `patient360_development`) are rejected when `ENVIRONMENT=production`.
- Store secrets in Render/Vercel dashboards only — never in Git, Docker images, logs, or frontend variables.

**Make a new key:**

```bash
python -c "import secrets; print(secrets.token_hex(32))"
# or
openssl rand -hex 32
```

## Rotate JWT Key Without Logging Users Out

1. Generate a new key.
2. In Render, set:
   - `SECRET_KEY` = new key (signs new tokens)
   - `JWT_PREVIOUS_SECRET_KEY` = old key (still accepts active tokens)
3. Redeploy.
4. Wait `30` minutes (`ACCESS_TOKEN_EXPIRE_MINUTES`) so old tokens expire.
5. Delete `JWT_PREVIOUS_SECRET_KEY` and redeploy again.

## Where Secrets Live

- **Production:** Encrypted environment variables in Render / Vercel.
- **Local dev:** Untracked `.env` file (copied from `.env.example`).
