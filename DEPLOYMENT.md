# Free deployment guide

This setup uses one free Render API service, Neon Free PostgreSQL, and Cloudflare Pages for the React app and same-origin API/WebSocket proxy. The hosting bill can stay at $0 within current free-tier quotas. AI provider usage and any optional paid API features are separate; enter provider keys only in Render's secret environment settings.

## Free-tier limits

- Render Free web services sleep after 15 minutes without traffic and usually take about a minute to wake. One service consumes the 750 monthly free instance hours for a workspace, so this guide deploys one API service. The free service has limited CPU and memory and is intended for demos and low traffic, not an always-on production SLA. See [Render's free instance limits](https://render.com/docs/free).
- Neon Free currently provides 100 compute-hours and 1 GB storage per project. Keep the database and API in the same region to reduce database latency. Monitor usage and export important data yourself; this plan is not a managed production backup guarantee. See [Neon's free plan details](https://neon.com/blog/neon-free-plan-1-gb-per-project).
- Cloudflare Workers/Pages Functions have a 100,000 request/day Free limit and a 10 ms CPU limit per request. The proxy mostly waits on network I/O. See [Cloudflare Workers limits](https://developers.cloudflare.com/workers/platform/limits/). Cloudflare supports WebSocket proxying through `fetch`; see [WebSocket connections](https://developers.cloudflare.com/workers/runtime-apis/websockets/).
- Model providers, Slack, and GitHub set their own account, quota, and billing terms. Hosting for this app does not include AI inference credits.

## 1. Create a persistent free database

1. Use the existing Neon Free project in Ohio shown in your signed-in account. The Render API is set to Ohio so it can stay near that database.
2. Select the production branch/database and copy its **pooled** connection string. Keep it private. It may begin with `postgresql://`; the API normalizes it to the installed psycopg 3 SQLAlchemy driver.
3. Do not use Render's free PostgreSQL for this deployment: that database expires after 30 days.

## 2. Deploy the API on Render Free

1. Push this repository to GitHub and connect the existing API service to it. Reuse the existing Render service rather than creating a duplicate.
2. In Render, choose **New → Blueprint**, select this repository, and review `render.yaml`. It describes one Docker web service named `sahakarya-api` in Ohio on the Free plan.
3. In the API service's Environment settings, set `DATABASE_URL` to the Neon pooled connection string. Keep Render's generated `INTEGRATION_ENCRYPTION_KEY`; losing or rotating it makes saved connector credentials unreadable. This deployment uses `https://sahakarya-api.onrender.com` as the API origin for Telegram webhooks.
4. For an existing Blueprint, add any newly declared `sync: false` values manually in the Render API Environment page. In particular, verify `DATABASE_URL`, `DESCOPE_MANAGEMENT_KEY`, and `GEMINI_API_KEY` are set there; never put them in GitHub or frontend variables.
5. Deploy and wait for `/health/ready` to pass. The container runs Alembic migrations before starting FastAPI. The assigned API URL is `https://sahakarya-api.onrender.com`.

The API's first request after a sleep may be slow. The API has no local persistent disk dependency. Workspace records, extracted text, and search chunks are in PostgreSQL. With no R2 configuration, original uploads above 5 MiB are rejected and smaller uploads use legacy PostgreSQL blob storage.

## 3. Deploy the UI and same-origin proxy on Cloudflare Pages

1. Select the existing Cloudflare Pages project connected to this GitHub repository, or create it if it no longer exists.
2. Set **Root directory** to `frontend`, **Build command** to `npm ci && npm run build`, and **Build output directory** to `dist`.
3. Add the Pages environment variable `API_BASE_URL=https://sahakarya-api.onrender.com` without an API path. Set it for Production and Preview only if preview environments should reach the same API. Do not set `VITE_API_BASE_URL` in production; the browser should call the Pages same-origin proxy.
4. Set the public Descope frontend variables `VITE_DESCOPE_PROJECT_ID` and `VITE_DESCOPE_FLOW_ID=sahakarya-sign-up-or-in`. The frontend does not choose Outbound App IDs; the backend registry owns the GitHub/Slack allowlist.
5. Deploy. `frontend/functions/` supplies `/api/*` and `/health/*` proxies, and `frontend/public/_routes.json` limits the function routes to those paths. The browser uses the Pages hostname for sign-in cookies, REST calls, file downloads, and WebSocket chat.
6. The current Pages hostname is `https://sahakarya.pages.dev`.

## 4. Set the public origin and check the app

1. In Render's API Environment settings, set `CORS_ORIGINS`, `PUBLIC_APP_URL`, and `SLACK_FRONTEND_URL` to `https://sahakarya.pages.dev`, with no trailing slash. Keep `SESSION_COOKIE_SECURE=true` and `SESSION_COOKIE_SAMESITE=lax`; the Pages function proxy makes app requests same-origin.
2. Set `PUBLIC_API_URL=https://sahakarya-api.onrender.com` to the real public API origin (no path). Telegram webhooks require a publicly reachable HTTPS URL with a valid TLS certificate; localhost and private hosts cannot receive updates.
3. Set Render's `DESCOPE_PROJECT_ID` to the same project as Cloudflare Pages `VITE_DESCOPE_PROJECT_ID`. Keep `DESCOPE_MANAGEMENT_KEY` only in Render's private environment. Set `DESCOPE_GITHUB_OUTBOUND_APP_ID=github` and `DESCOPE_SLACK_OUTBOUND_APP_ID=slack` unless the backend registry is deliberately configured to other allowlisted app IDs. Descope sign-in and Outbound Apps are separate: create the GitHub and Slack Outbound Apps in that project, use those exact IDs, and allow the Pages origin for their connect/return flow. The management key must be able to list connected app IDs, fetch a user's Outbound token, and remove a token on disconnect.
4. The Slack callback is `https://sahakarya.pages.dev/api/v1/integrations/slack/oauth/callback`; register that exact URL with the Slack app if using Slack OAuth instead of Descope. Cloudflare Pages forwards it to the API.
5. Redeploy/restart the API after changing its environment, then deploy the Pages site.
6. Visit the Pages URL. Verify Descope sign-in, create a project and task, upload/search a small file, post a chat message, and confirm the notification feed works.

## 5. Add optional integrations and AI

- Add AI provider credentials in Render API environment variables. Gemini (`GEMINI_API_KEY` with `GEMINI_MODEL=gemini-3.1-flash-lite`) is the default and has a provider free tier subject to account quota. Cloudflare Workers AI is an alternative (`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, optional `CLOUDFLARE_MODEL`). For Cloudflare, create a token with **Workers AI Read** permission. xAI (`XAI_API_KEY`, `XAI_MODEL=grok-4.3`) is optional and may incur metered charges. The app sends bounded evidence; a model's large context window does not raise SAHAKARYA's per-request limit. Never put keys in GitHub, chat, browser storage, or `VITE_` variables.
- For Descope-backed GitHub/Slack connections, keep `DESCOPE_MANAGEMENT_KEY` in Render only and confirm `DESCOPE_PROJECT_ID` plus the backend Outbound App IDs match Descope. The catalog uses Descope's management API to list the signed-in user's connected app IDs. Only GitHub and Slack have Descope adapters; unknown app IDs display **Unsupported adapter** and are never called. The public project ID and flow ID are configured in Cloudflare Pages; never put the management key in a `VITE_` variable.
- GitHub: create a fine-grained PAT limited to selected repositories. Use **Metadata: Read-only** and **Contents: Read-only** for private repository reads; add **Issues: Read-only** or **Pull requests: Read-only** only for those searches. Grant **Issues: Read and write** only when the owner intends to use the separate reviewed issue flow. Submit the PAT only in **Integrations**, never in a prompt, screenshot, source file, or log.
- Slack: create a Slack app, set `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, and any required `SLACK_USER_SCOPES` in Render, and register the exact Pages callback URL from step 4. Connect a test workspace and verify authorized channel access.
- Telegram: in [BotFather](https://t.me/BotFather), run `/newbot`, then enter its token only in the Telegram card in **Integrations**. SAHAKARYA checks `getMe`, registers the webhook, and confirms it with `getWebhookInfo`; the token is encrypted at rest. Add the bot to a group, run `/setprivacy`, select the bot, and disable privacy if ordinary group messages are required. Send a new message so the group appears for explicit workspace/project association. Only new messages received by enabled groups are saved and indexed for assistant evidence; the Bot API does not provide historical group-message sync.
- Keep Render's generated `INTEGRATION_ENCRYPTION_KEY` stable. Integration tokens are encrypted in the database using this key.

### Optional: 50 MiB file uploads with Cloudflare R2

To allow files larger than the 5 MiB PostgreSQL fallback limit, create an R2 bucket and S3 API credentials in Cloudflare. Add these variables to the Render API service:

- `FILE_STORAGE_ENDPOINT`: `https://<account-id>.r2.cloudflarestorage.com`
- `FILE_STORAGE_BUCKET`: the bucket name
- `FILE_STORAGE_ACCESS_KEY_ID`: the R2 access key ID
- `FILE_STORAGE_SECRET_ACCESS_KEY`: the R2 secret access key

The API stores the original object in R2 and records its object key and metadata in PostgreSQL. New uploads use R2 whenever it is configured. The per-file limit is 50 MiB. Upload progress and transfer errors are shown in the UI; uploads use a single request and are not resumable. Check [current R2 pricing and free usage limits](https://developers.cloudflare.com/r2/pricing/) before relying on a no-cost quota.

### Invitations and sign-in

Email/password login is the default. In Cloudflare Pages, leave `VITE_ENABLE_DESCOPE_AUTH` unset or set it to `false`; this prevents a browser Descope flow from blocking sign-in while retaining Descope Outbound integration support. In Render, use `SESSION_COOKIE_SECURE=true` and `SESSION_COOKIE_SAMESITE=none` when the frontend and API use different sites.

The Render API sends invitation mail through Descope when `DESCOPE_PROJECT_ID` and `DESCOPE_MANAGEMENT_KEY` are configured. In Descope, enable invitation email delivery and set the invitation URL/template. To send to a user already active in Descope, also set a verified `INVITATION_FROM_EMAIL` and either `RESEND_API_KEY` or `BREVO_API_KEY`; these use HTTPS APIs. Render's free service cannot send outbound SMTP, so `INVITATION_SMTP_*` settings are not used. The app returns a delivery status; if no provider accepts the email, the owner can still copy the one-time invitation link. The recipient can create an account or sign in through the link, and a matching email joins them directly to the invited workspace.

## Operational limits

This free setup is suitable for a hackathon demo and low-volume evaluation. A sleeping API, shared free quotas, limited compute/storage, and no production backup/SLA should be expected. Save database exports before important demos. Upgrade only if the app needs always-on responses, larger data, guaranteed backups, or higher throughput.

Do not paste passwords, database URLs, or API tokens into chat. Add them directly to the corresponding provider's secret settings. Live deployment requires signed-in Neon, Render, Cloudflare, and (for external integrations) model/GitHub/Slack accounts.
