# Deployment status and guide

**Status snapshot:** 2026-11-29
**Mode:** Free demo deployment
**GitHub repository:** https://github.com/vinay-hosur/Sahakarya

## Current services

| Service | Plan / location | URL | State |
| --- | --- | --- | --- |
| React static site | Render Free | https://sahakarya-web.onrender.com | Deployed |
| FastAPI API | Render Free Docker service, Ohio | https://sahakarya-api-ewnx.onrender.com | Deployed; readiness returned HTTP 200 |
| PostgreSQL | Render Free, Ohio | Internal Render connection from the Blueprint | Provisioned; migrations ran at API startup |

The live login page was confirmed loading. A full sign-in, AI completion, GitHub connection, Slack connection, and external write were not smoke-tested after deployment.

The current Blueprint is in render.yaml. It provisions the API, static site, and PostgreSQL together. Both services use manual deploys (autoDeploy is false). The manifest is set to this repository; confirm in the Render dashboard that the existing services are linked to this repository before syncing the Blueprint. The deployed resources were initially provisioned through a different repository, so do not create duplicate services blindly.

## Free-tier limits

- Render Free web services sleep after 15 minutes idle and may take about a minute to wake. See [Render free instance limits](https://render.com/docs/free).
- Render Free PostgreSQL is limited to 1 GB and expires 30 days after creation, followed by a 14-day recovery period before deletion. Export important data and migrate to a durable database before expiry. See [Render free services](https://render.com/docs/free).
- This setup has no production SLA or managed backup guarantee. Treat it as a hackathon/demo environment.
- Model-provider usage, email, object storage, and third-party integration quotas are separate from Render hosting.

## Remaining environment configuration

The Blueprint includes public Descope project configuration and GitHub/Slack Outbound App IDs, but it deliberately does not contain private credentials.

- Add the rotated DESCOPE_MANAGEMENT_KEY to the API service's Render secret environment settings before relying on backend Descope management operations or GitHub/Slack Outbound Apps. The rotated key is in the local ignored .env only; it has not been sent to Render.
- DEFAULT_REASONING_PROVIDER is set to openai and OPENAI_MODEL is configured, but OPENAI_API_KEY is not set in the deployed service. Add a provider key through Render's secret settings or select a provider that is configured.
- Keep Render's generated INTEGRATION_ENCRYPTION_KEY stable. Rotating it makes previously encrypted fallback credentials unreadable.
- R2 is not configured. Files above the PostgreSQL fallback limit of 5 MiB require R2 settings. Resend is not configured, so workspace invites use copyable links rather than email.
- Configure the deployed origin in Descope's allowed domains and each Outbound App redirect URL. Verify the sign-up/sign-in flow and OAuth connection in a test workspace.

Never commit provider secrets, database URLs, or management keys. Do not place private values in VITE_ variables.

## Local development

Requirements: Node 20.19+ or 22.12+, Python 3.12+, uv, and Docker Desktop with Docker Engine running.

For a new checkout, copy .env.example to .env only if .env does not already exist. Never overwrite a working local .env.

1. Start PostgreSQL from the repository root with **docker compose up -d db**.
2. From backend, run **uv sync**, then **uv run alembic upgrade head**.
3. From backend, run **uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000**.
4. From frontend, run **npm ci**, then **npm run dev**. Open http://localhost:5173.
5. For the containerized full stack, run **docker compose up --build -d** from the repository root and open http://localhost:8080.

The API applies Alembic migrations before accepting traffic. Check liveness at /health/live and database readiness at /health/ready. API docs are available at /docs on the API host.

## Manual Render deployment flow

1. Confirm the Blueprint and existing Render services point to https://github.com/vinay-hosur/Sahakarya on branch main.
2. In Render, sync the Blueprint and inspect the proposed diff. Reuse the existing services/database; do not create duplicates.
3. Add private values through the Render dashboard, preserving the generated integration encryption key.
4. Deploy the API and web service manually.
5. Check https://sahakarya-api-ewnx.onrender.com/health/live and /health/ready, then verify the web app and sign-in.
6. Export the free Postgres data before expiry. Decide on Neon or another durable PostgreSQL provider before this demo database expires, then update DATABASE_URL and test a migration/backup restore.

For feature and privacy background, see [DEVELOPER_HANDOFF.md](DEVELOPER_HANDOFF.md). For endpoint details, see [API_DOCUMENTATION.md](API_DOCUMENTATION.md).
