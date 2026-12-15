# Deployment Architecture

Patient360 production hosting uses the following providers:

- **Frontend:** Vercel, building the Vite application from `frontend/` and serving the SPA.
- **Backend and worker:** Render, using `render.yaml` for service definitions. The web process binds to Render's `$PORT` and exposes `/health/ready` as its readiness check.
- **Relational database:** the existing managed PostgreSQL provider, configured through the backend's `DATABASE_URL` secret.
- **Vector database:** the existing Qdrant provider, configured through `QDRANT_URL` and `QDRANT_API_KEY`.

Vercel's root `vercel.json` routes `/api/*` and `/health*` to `https://patient360-backend.onrender.com`; all other paths use the SPA entry point. Configure the production Vercel project to build the Vite frontend and keep backend credentials exclusively in Render's environment.

Google Cloud is not part of the supported deployment architecture. Local Docker Compose configuration remains available for development and self-managed environments.
