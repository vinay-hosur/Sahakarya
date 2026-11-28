# SAHAKARYA

SAHAKARYA is a native collaboration workspace for projects, tasks, knowledge documents, decisions, and shared activity. Workspace owners can invite members and manage member/viewer roles. MCP integrations extend the native workspace with external context and reviewed actions.

## Requirements

- Node.js 20.19+ or 22.12+ (Node 24 is supported by Vite's current guide)
- Python 3.12+
- `uv`
- Docker Desktop with the Docker Engine running for the PostgreSQL service

## Local setup

1. Copy `.env.example` to `.env` at the repository root if it does not exist. Keep existing local secrets private; do not replace them with the blank example values.
2. Start PostgreSQL:

   ```powershell
   # Start Docker Desktop first and wait for its Engine to become ready.
   docker compose up -d db
   ```

   The database image is PostgreSQL 17. The health endpoint reports database readiness separately from API liveness.

3. Install backend dependencies and apply the migration:

   ```powershell
   cd backend
   uv sync
   uv run alembic upgrade head
   ```

4. In a terminal from `backend`, run the API:

   ```powershell
   uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```

5. In a second terminal from `frontend`, install and run the UI:

   ```powershell
   npm install
   npm run dev
   ```

Open `http://localhost:5173`. Use the plain `npm run dev` command in PowerShell; don't pass the host address as a positional argument. The dashboard reads `/health/live` and `/health/ready` from the API. Readiness reports the database dependency honestly; it does not simulate a successful database connection.

### Run the full stack in Docker

For a single-command containerized demo, copy `.env.example` to `.env`, keep the development cookie setting for local HTTP, then run:

```powershell
docker compose up --build -d
```

Open `http://localhost:8080`. The stack starts PostgreSQL, applies Alembic migrations before the API accepts traffic, and serves the frontend build through Nginx with API and WebSocket proxying. Check service health with `docker compose ps` and logs with `docker compose logs -f api`. Stop the services with `docker compose down`; this preserves the named database volume. The default database password and HTTP cookie settings are for local development only. For an internet-facing deployment, override them, terminate TLS, set `SESSION_COOKIE_SECURE=true`, and configure a trusted origin.

### Free managed deployment

The included [`render.yaml`](render.yaml) creates one free Docker API service in Ohio, alongside the existing Neon Free PostgreSQL project. Cloudflare Pages serves the React app and same-origin REST/WebSocket proxy. This avoids Render's 30-day free database expiration while keeping app hosting within the free tiers. Expect the Render API to sleep after 15 minutes idle and wake slowly; Neon and Cloudflare have usage caps, and AI provider usage is separate. Current limits are documented by [Render](https://render.com/docs/free), [Neon](https://neon.com/blog/neon-free-plan-1-gb-per-project), and [Cloudflare](https://developers.cloudflare.com/workers/platform/limits/).

Follow [DEPLOYMENT.md](DEPLOYMENT.md): create the Neon database, deploy the Render Blueprint with its pooled `DATABASE_URL`, then deploy `frontend/` to Cloudflare Pages with `API_BASE_URL` pointing at Render. Add the Pages origin to Render's `CORS_ORIGINS`, `PUBLIC_APP_URL`, and `SLACK_FRONTEND_URL`; set `PUBLIC_API_URL` to the Render API URL. Keep the generated `INTEGRATION_ENCRYPTION_KEY` stable. AI, Resend, and storage credentials belong only in Render's secret settings; GitHub and Telegram credentials are submitted through **Integrations**. Never put credentials in chat, source files, or `VITE_` variables.

## Accounts and workspaces

Passwords must be at least 12 characters and are stored as Argon2 hashes. The API issues opaque, HTTP-only session cookies and stores only a SHA-256 hash of each session token. Production cookies are `Secure` by default; set `SESSION_COOKIE_SECURE=false` only for local HTTP development. A same-site origin check protects cookie-authenticated writes.

Protected workspace routes require a valid session and membership. Workspace roles are owner, admin, member, and viewer. Viewers can read native project data and the activity timeline; owners, admins, and members can create records and comments. Workspace admins can manage member/viewer access; only the owner can grant or manage the admin role. Document edits are restricted to the document owner or a workspace owner/admin.

## Native demo walkthrough

The native project/task workflow runs without GitHub or another external service:

1. Open `http://localhost:5173` and register or sign in.
2. In your workspace, add a description of the team's purpose. The Workspace overview shows the real member/project counts, recent audit-backed updates, and shortcuts into projects, team, messages, and activity. Create a project such as **Authentication reliability** and add a short objective.
3. In the project card, select **Project overview** to see record-based task counts, overdue/due-soon tasks, blockers, priorities, and recent decisions. Select **View tasks** to add a task such as **Verify token refresh after sign-in**, choose its priority, due date, labels, prerequisite tasks, and workspace assignee.
4. Change the task status from `todo` to `in progress`, change its assignee, review its change history, and remove a task with the explicit delete confirmation. A prerequisite cannot be deleted while another task depends on it. With a configured AI provider and project evidence, use **Evidence-backed task drafts** to generate cited suggestions, edit them, and explicitly create selected tasks.
5. Open **Comments**, post a project note, and confirm it appears with your name and timestamp.
6. Open **Knowledge** and create a project-linked note with a category and tags. Edit it, review **Versions**, and add a comment. You can also import a small PDF, DOCX, Markdown, or TXT file; its text is extracted and indexed for search, and the original remains downloadable.
7. Open **Decisions** and record a decision with reasoning, alternatives, and supporting document/task evidence.
8. Open **Messages** to create a workspace channel and chat. Mention teammates by selecting their email in the composer; task comments accept `@teammate@email` mentions. Assignment, task comments, and mentions appear in each recipient's notification bell. In **AI Assistant**, ask across native projects, tasks, documents, decisions, saved memory, and retrieved GitHub context. The shared conversation persists across visits. Workspace members can save or remove memories, choose a configured AI provider, and use the onboarding brief, open-work summary, and project update starters. **Knowledge** also supports lexical file/document search; choose **Ask AI from excerpts** only when you want matched passages sent to a configured provider.
9. Open **Activity** to review the project timeline. Open **Team** to create a secure invitation link, optionally send it by email, review invitation status, resend or revoke an invite, and manage workspace access. The invited person must sign in using the invited email before accepting.

Projects, tasks, documents, extracted text, search chunks, chat messages, decisions, comments, and membership changes are stored in PostgreSQL. Uploaded file bytes are stored in Cloudflare R2 when object storage is configured; without R2, files up to 5 MiB use the legacy PostgreSQL storage path. Files can be up to 50 MiB when R2 is configured. Changes appear in the activity timeline where applicable. The native demo does not require an integration token. Email delivery for invites is optional; without Resend configuration, the owner copies the one-time invitation link and shares it through their own channel.

## MCP integrations

GitHub and Slack connect to their fixed remote MCP endpoints using the MCP Python SDK over Streamable HTTP, probe the protocol, and list tools. The UI shows **Verified** after the handshake succeeds; this does not verify every future read/write operation. Descope Outbound Apps can hold the user-authorized GitHub and Slack OAuth tokens. SAHAKARYA retrieves each token server-side when it reads provider context or executes an already-approved GitHub issue action; tokens are not saved in the SAHAKARYA database. Without Descope configuration, the legacy GitHub PAT and Slack OAuth setup remains available.

To enable Descope sign-in and provider connections, set `DESCOPE_PROJECT_ID` and `DESCOPE_MANAGEMENT_KEY` in the API environment, and set the same project ID as `VITE_DESCOPE_PROJECT_ID` in the frontend environment. Set `VITE_DESCOPE_FLOW_ID` to `sahakarya-sign-up-or-in` (or the flow ID configured for this app). The default Outbound App IDs are `github` and `slack`; override them with `DESCOPE_GITHUB_OUTBOUND_APP_ID` / `VITE_DESCOPE_GITHUB_OUTBOUND_APP_ID` and `DESCOPE_SLACK_OUTBOUND_APP_ID` / `VITE_DESCOPE_SLACK_OUTBOUND_APP_ID` if the project uses other IDs. Add the app origin to Descope's approved domains and register the same app origin as each Outbound App's redirect URL. For local development, that origin is `http://localhost:5173`; deployments should use their HTTPS frontend origin. Configure the sign-up/sign-in flow and allowed login methods in Descope before enabling this environment configuration.

Run the database migration before starting the API:

```powershell
cd backend
uv run alembic upgrade head
```

The backend validates Descope's session JWT, links existing users only when Descope reports a verified email, and then issues SAHAKARYA's existing HTTP-only cookie session. Workspace membership and role checks continue to control access. Once `DESCOPE_PROJECT_ID` is configured, local password sign-in and registration endpoints are disabled. Provider tokens stay in Descope; the management key is backend-only and must never use a `VITE_` variable. If the frontend and API use different sites, configure `SESSION_COOKIE_SAMESITE=none` and `SESSION_COOKIE_SECURE=true`; keep `lax` for same-site deployments and local development.

If Descope is not configured, the connector UI retains the legacy GitHub PAT and Slack OAuth options. That path uses `INTEGRATION_ENCRYPTION_KEY`; generate a Fernet key from the `backend` directory:

```powershell
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Put the generated value in the root `.env`, then restart the API. Legacy-path credentials are encrypted before they are stored in PostgreSQL; they are never returned by the API or sent to the browser after submission. The endpoint is fixed per provider to prevent arbitrary outbound requests. GitHub repository questions retrieve repository metadata and a compact file-structure summary by default. In **Gather context**, a per-request checkbox is required before README text, code-search matches, and up to three relevant source/configuration excerpts are sent to the selected AI provider. Owners, admins, and members can opt in; viewers cannot send source text to a provider. Those excerpts are omitted from saved workspace evidence and are excluded from the shared assistant. A database migration replaces previously cached GitHub README/source/code-search text with redacted markers and removes their derived embeddings. Repository names, file names, and GitHub links can still be included in structure-based insights. Public repository metadata and tree reads can use GitHub's anonymous API; a saved token with narrow repository access will not block those reads. For private repositories, grant **Metadata: Read-only** and **Contents: Read-only**. Grant issue/pull request read access only for those searches; use Issues write only for the separate reviewed issue action. See [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md).

For the legacy Slack OAuth fallback, register an internal or Marketplace Slack app and configure `SLACK_CLIENT_ID` and `SLACK_CLIENT_SECRET` in `.env`; set `SLACK_FRONTEND_URL` to the public app URL. If `SLACK_REDIRECT_URI` is unset, the API derives `https://<app-host>/api/v1/integrations/slack/oauth/callback` from that frontend URL. Register the exact callback URI with Slack. Set `SLACK_USER_SCOPES` to the user scopes your Slack app is allowed to request. After restart, workspace owners, admins, and members can connect Slack in **Integrations**. The OAuth start endpoint uses short-lived, single-use state; Slack tokens are encrypted at rest and revoked when disconnected. See [Slack OAuth setup](https://docs.slack.dev/authentication/installing-with-oauth/), the [Slack MCP server guide](https://docs.slack.dev/ai/slack-mcp-server/), and [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md). Live Slack cannot be verified until those app settings and a reachable HTTPS callback are supplied.

For Telegram, create a bot with [BotFather](https://t.me/BotFather), set `PUBLIC_API_URL` to the reachable HTTPS Render origin, then connect it in **Integrations**. Add it to the intended group and use BotFather's `/setprivacy` if the bot needs ordinary group messages. SAHAKARYA discovers a group after receiving a new message; an owner/admin/member must explicitly enable and associate that group. Telegram does not provide this bot with historical group messages. Live delivery requires a real bot token and a deployed public webhook; automated tests use a mocked Bot API.

To send invitations by email, configure `RESEND_API_KEY` and a verified `INVITATION_FROM_EMAIL`. Without these values, invitation creation still returns a secure, copyable invitation link. The token is hashed in the database and can be used once by the matching email address.

To support uploads above 5 MiB, create a Cloudflare R2 bucket and S3 API credentials. Set `FILE_STORAGE_ENDPOINT` (`https://<account-id>.r2.cloudflarestorage.com`), `FILE_STORAGE_BUCKET`, `FILE_STORAGE_ACCESS_KEY_ID`, and `FILE_STORAGE_SECRET_ACCESS_KEY` on the API. New uploads are written to R2 when configured, and PostgreSQL stores only their metadata and object key. Check [Cloudflare R2 pricing](https://developers.cloudflare.com/r2/pricing/) for current free usage and operation limits; the app's 50 MiB per-file limit does not guarantee that external storage usage remains free.

## Context and reviewed actions

The **AI Assistant** keeps a shared conversation for the workspace and answers from matching native projects, tasks, knowledge files, decisions, saved memory, Telegram messages, and non-code GitHub context. It never receives GitHub source files or README excerpts. Starter prompts guide onboarding briefs, open-work summaries, and project updates. Replies show citations, provider/model, token usage when the provider reports it, and a persisted evidence breakdown that separates facts, interpretations, recommendations, unknowns, and conflicting records. If lexical retrieval finds no matching workspace evidence, the assistant returns a follow-up request without calling the model. **Knowledge** remains available for direct lexical search through documents and uploaded files; “Ask AI from excerpts” explicitly sends matched passages to a configured provider and shows the same evidence breakdown. The **Integrations** workbench searches discovered, allowlisted MCP read tools. GitHub repository count/list and repository understanding use authenticated REST endpoints; repository structure insights use metadata and a compact structure summary by default, while README, code-search, and source/configuration excerpts require the per-request checkbox. Opted-in README/source text is not retained in saved workspace evidence, and the privacy migration clears previously cached GitHub source text and embeddings and redacts saved AI replies that cited it. Retrieved evidence is bounded and ranked; citations are checked against the records supplied to the model.

Optional grounded synthesis supports OpenAI Responses, Anthropic Messages, Google Gemini, Groq Responses, xAI Responses, and Cloudflare Workers AI. Set the provider credentials and model in the backend environment; users can choose among configured providers. Gemini 3.1 Flash-Lite (`gemini-3.1-flash-lite`) is a no-cost starting point with a 1,048,576-token model context window, subject to the active project’s quotas. Cloudflare Workers AI is an additional no-cost option on its Free plan, with a 10,000-Neuron daily allocation; SAHAKARYA defaults to `@cf/google/gemma-4-26b-a4b-it`, whose documented context window is 256,000 tokens. Configure `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`; the model is configurable with `CLOUDFLARE_MODEL`. Cloudflare requests use its OpenAI-compatible chat-completions endpoint. Each reasoning call sends at most six evidence records, caps each record at 1,800 characters, caps evidence at 12,000 characters total, and includes at most two recent chat messages of 400 characters each. Grounded answers are capped at 900 generated tokens; task proposals are capped at 1,000. These are application limits, not a promise about provider billing or exact tokenization. Provider token counts are shown where available. Source text is treated as untrusted data; unsupported claims are directed to ask for more evidence, and citations are validated against supplied records. API keys remain server-side. Without a configured provider, lexical search and manual issue drafting remain available.

Assistant messages and saved workspace memory are persisted in PostgreSQL. Memory entries are shared with workspace members and can be scoped to one project. Owners and members can add or remove memories. The assistant uses the recent shared conversation, matching native documents, project/task/decision records, saved memory, and previously retrieved MCP context. Each request remains grounded in bounded records and may cite them; it cannot execute an action from chat. GitHub issue creation remains a separate reviewed action flow.

When GitHub is verified, select evidence to cite, enter the repository and issue content, review the exact body and SHA-256 hash, and explicitly approve it before execution. The executor permits only the discovered GitHub `create_issue` tool, rechecks the approval hash, adds a unique action reference, searches for that reference before a write or retry, and records the confirmed result. An uncertain MCP write is not repeated unless reconciliation finds the original issue. This path has been tested against a local MCP test server; a real issue write still requires owner-provided credentials and repository permissions.

## Current product scope

The native ecosystem includes workspace-scoped projects, tasks with assignment, labels, dependencies, immutable history, comments, @email mentions, deletion, and cited AI task drafts with explicit human creation; assignment/comment/chat notifications; deterministic project overviews; versioned knowledge documents and file imports; lexical document search with optional explicitly requested grounded answers; project decisions with history and linked evidence; persistent workspace chat; a permission-filtered activity timeline; secure workspace invitations; and admin/member roles. Remaining engineering gaps include resumable uploads, document deletion/version restore, decision comments, ownership transfer, safe workflows, multi-instance chat pub/sub, OCR, semantic/vector search, rate limiting, and automated backup/monitoring. Live AI/GitHub/Slack/Telegram operations need working provider credentials and workspace permissions; large uploads need R2 configuration and invitation emails need Resend configuration. See [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md), [PRODUCT_ROADMAP.md](PRODUCT_ROADMAP.md), and [TASK_TRACKER.md](TASK_TRACKER.md).

## Checks

Backend:

```powershell
cd backend
uv run pytest
uv run ruff check app tests
```

Frontend:

```powershell
cd frontend
npm run build
npm run lint
```

API docs are available at `http://localhost:8000/docs` in the separate-dev-server setup and `http://localhost:8080/docs` in the full Docker stack. Health endpoints are `/health/live` and `/health/ready`.
The endpoint inventory is in [API_DOCUMENTATION.md](API_DOCUMENTATION.md). Latest executed checks are recorded in [TEST_REPORT.md](TEST_REPORT.md).

## Configuration and security

Backend settings are read from environment variables and an optional backend `.env` file. Never add API keys or credentials to the frontend's `VITE_` environment variables. The committed `.env.example` contains only local development defaults. The local PostgreSQL password in Compose is for disposable development use; replace it for any shared or deployed environment.

The optional AI adapters support OpenAI, Anthropic, Gemini, Groq, and xAI; no model keys are set in the checked-in example. MCP credentials are per workspace, and a connector is marked as connected only after a real protocol and tool-discovery check. See [DECISIONS.md](DECISIONS.md) and [TASK_TRACKER.md](TASK_TRACKER.md).
