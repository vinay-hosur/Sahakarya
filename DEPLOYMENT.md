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

The live login page was confirmed loading. A full sign-in, AI completion, GitHub connection, Slack connection, and external write were not smoke-tested after deployment. A live `/api/v1/meta` check on 29 November 2026 reported `reasoning_configured: false` and `descope_outbound_configured: false`, so AI synthesis and Descope-backed provider connections were not ready on the deployed API at that time.

The current Blueprint is in render.yaml. It provisions the API, static site, and PostgreSQL together. Both services use manual deploys (autoDeploy is false). The manifest is set to this repository; confirm in the Render dashboard that the existing services are linked to this repository before syncing the Blueprint. The deployed resources were initially provisioned through a different repository, so do not create duplicate services blindly.

The API and UI use separate `*.onrender.com` hosts. The API session cookie must therefore use `SESSION_COOKIE_SAMESITE=none` with `SESSION_COOKIE_SECURE=true`; the Blueprint now sets both. Some browsers or privacy settings block third-party cookies entirely. For the most reliable browser sign-in, put the API behind a same-origin proxy (the repository already has Cloudflare Pages Functions under `frontend/functions/`) or use a custom same-site domain arrangement.

## Free-tier limits

- Render Free web services sleep after 15 minutes idle and may take about a minute to wake. See [Render free instance limits](https://render.com/docs/free).
- Render Free PostgreSQL is limited to 1 GB and expires 30 days after creation, followed by a 14-day recovery period before deletion. Export important data and migrate to a durable database before expiry. See [Render free services](https://render.com/docs/free).
- This setup has no production SLA or managed backup guarantee. Treat it as a hackathon/demo environment.
- Model-provider usage, email, object storage, and third-party integration quotas are separate from Render hosting.

## Remaining environment configuration

The Blueprint includes public Descope project configuration and GitHub/Slack Outbound App IDs, but it deliberately does not contain private credentials. It declares `DESCOPE_MANAGEMENT_KEY`, `GEMINI_API_KEY`, and `XAI_API_KEY` as dashboard-supplied secrets. For an already-created Render service, Render does not add newly declared `sync: false` variables during a Blueprint sync; add these keys manually in the API service's Environment page.

- Add the rotated DESCOPE_MANAGEMENT_KEY to the API service's Render secret environment settings before relying on backend Descope management operations or GitHub/Slack Outbound Apps. The rotated key is in the local ignored .env only; it has not been sent to Render.
- The live API reported no configured reasoning provider. The Blueprint now selects Gemini 3.1 Flash-Lite as the default; Google lists a free tier, subject to account quotas. Add `GEMINI_API_KEY` in Render. `XAI_API_KEY` is optional and may incur metered charges. Verify `/api/v1/meta` reports the expected provider before asking the Assistant to synthesize an answer.
- The live API reported Descope Outbound Apps as unconfigured. Add `DESCOPE_MANAGEMENT_KEY` in the API service's secret environment settings. Descope sign-in uses the public project ID; GitHub/Slack Outbound Apps additionally need the backend management key and matching app IDs in Descope.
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
5. Check https://sahakarya-api-ewnx.onrender.com/health/live and /health/ready, then check `/api/v1/meta` for `descope_auth_configured`, `descope_outbound_configured`, and `reasoning_configured`. Verify the web app and sign-in in a normal browser session.
6. Export the free Postgres data before expiry. Decide on Neon or another durable PostgreSQL provider before this demo database expires, then update DATABASE_URL and test a migration/backup restore.

For feature and privacy background, see [DEVELOPER_HANDOFF.md](DEVELOPER_HANDOFF.md). For endpoint details, see [API_DOCUMENTATION.md](API_DOCUMENTATION.md).
