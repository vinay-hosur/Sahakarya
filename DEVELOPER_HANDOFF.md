# SAHAKARYA developer handoff

**Prepared:** 29 November 2026

**Repository:** [vinay-hosur/Sahakarya](https://github.com/vinay-hosur/Sahakarya)

**Restoration commit:** `e517587` on GitHub `main`, restoring the local Limitless feature set while retaining Descope auth/provider support.

**Purpose:** Give a new developer enough product, architecture, implementation, verification, and deployment context to continue work in a separate Codex session.

> Start by reading this file, [`README.md`](README.md), [`LIMITLESS_SAHAKARYA_SRS_Implementation_Blueprint.docx`](LIMITLESS_SAHAKARYA_SRS_Implementation_Blueprint.docx), [`ARCHITECTURE.md`](ARCHITECTURE.md), [`TASK_TRACKER.md`](TASK_TRACKER.md), and [`TEST_REPORT.md`](TEST_REPORT.md). This handoff summarizes them; the SRS and code remain the source of truth. The task tracker and test report were written before the current revision and are historical where noted below.

## 1. Product in one page

SAHAKARYA is a shared collaboration workspace for a small software team. It keeps projects, tasks, knowledge, decisions, chat, and team activity together, then adds permission-aware context retrieval and AI assistance. MCP integrations can bring in external tool context. For consequential external writes, the app must show a proposal and require a person to approve it.

The intended product path is:

1. A teammate signs in and selects a workspace/project.
2. They connect a supported provider or use native workspace records.
3. They explicitly ask a question or gather context. The backend checks membership and provider access, retrieves bounded evidence, and keeps source IDs/URLs.
4. If requested and configured, a selected AI provider drafts an answer grounded in that evidence. The UI separates evidence, interpretation, recommendation, unknowns, and conflicts and displays citations.
5. For supported work, the app can draft an editable, typed task or external action. The model cannot execute the action.
6. A user reviews and approves the exact external payload. The backend validates authorization and the payload, executes an allowlisted provider operation, reconciles uncertain outcomes, and records the result.

The original hackathon MVP is narrower than the full product direction: demonstrate a reliable vertical slice from discussion/context → retrieved evidence → grounded reasoning → proposed task/action → human approval → one confirmed write. The SRS calls for two connected sources if feasible, but explicitly says not to claim support before an end-to-end test. A clearly labelled demo dataset was recommended as a fallback; there is no shipped auto-seeded demo workspace today.

## 2. Specification and reference links

- Team source repository: [https://github.com/vinay-hosur/Sahakarya](https://github.com/vinay-hosur/Sahakarya)
- User-provided MCP reference: [MCPHackathon feature overview](https://github.com/SiddharthaChakrabarty/MCPHackathon#features)
- Main product/engineering specification: [`LIMITLESS_SAHAKARYA_SRS_Implementation_Blueprint.docx`](LIMITLESS_SAHAKARYA_SRS_Implementation_Blueprint.docx)
- Original pitch: [`LIMITLESS_Track1.pptx`](LIMITLESS_Track1.pptx)
- Submitted video: [`SAHAKARYA_LIMITLESS_wHACKiest26.mp4`](SAHAKARYA_LIMITLESS_wHACKiest26.mp4). Its interaction details have not been validated as a reliable specification.
- Architecture: [`ARCHITECTURE.md`](ARCHITECTURE.md)
- Product status: [`IMPLEMENTATION_AUDIT.md`](IMPLEMENTATION_AUDIT.md), [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md), [`PRODUCT_ROADMAP.md`](PRODUCT_ROADMAP.md), [`TASK_TRACKER.md`](TASK_TRACKER.md)
- API endpoints: [`API_DOCUMENTATION.md`](API_DOCUMENTATION.md); a running API also exposes `/docs`.
- Integration setup: [`INTEGRATION_GUIDE.md`](INTEGRATION_GUIDE.md)
- Free deployment: [`DEPLOYMENT.md`](DEPLOYMENT.md)

### SRS non-negotiables

- Keep a modular monolith: React/Vite frontend, FastAPI backend, PostgreSQL persistence.
- MCP/provider-specific code stays behind backend connector logic; the browser never receives provider secrets.
- Check workspace authorization on every protected read and write.
- Treat retrieved messages, documents, issues, and other external text as untrusted data, never as system instructions.
- AI may return a typed proposal; only server-side policy decides authorization and whether/how to execute it.
- External writes require explicit human approval bound to the exact canonical payload; changing the payload invalidates approval.
- Use idempotency/reconciliation. An ambiguous timeout is not success and must not cause a blind duplicate write.
- Preserve provenance for every evidence item and show the source to the user.
- Keep mocks/demo records visibly distinct from live provider results.
- Do not invent a successful provider result, connector capability, source, or URL.

### SRS requirement coverage summary

The original blueprint’s P0 requirements cover identity/workspaces, connector setup and secret protection, tested MCP discovery, retrieval and attribution, bounded context, grounded answers/citations, typed proposals, preview/approval, execution, duplicate protection, auditability, honest failures, and a demo fallback. P1 covers connector lifecycle, project scoping, history, and usage limits. The nonfunctional requirements include authorization, TLS/secrets, minimal disclosure to AI, audit logs, typed/modular code, bounded calls, usable evidence/approval UI, correlation IDs, database integrity, and accessibility.

| SRS area | Current status |
| --- | --- |
| Authentication, workspaces, projects, team roles | Implemented for workspace-level owner/admin/member/viewer policy. Project membership is not separately scoped. |
| Native collaboration | Projects, tasks, knowledge, decisions, activity, persistent workspace chat, mentions, and notifications implemented. |
| MCP connection and provenance | GitHub and Slack handshake/tool discovery and source-linked context paths exist. A green “Verified” means handshake + capability discovery, not that every provider permission/read/write works. |
| Grounded AI and citations | Implemented for configured adapters and bounded saved/retrieved workspace evidence. If evidence is absent the intended behavior is to state that limitation. Successful live model responses depend on provider quota. |
| Action proposal and approval | Native task drafts are editable and require explicit creation. GitHub issue writes have a separate reviewed flow, exact payload hash and reconciliation logic. Full permission/payload review and live write verification remain. |
| Demo data | No auto-seeded workspace. Create clearly labelled demo records manually before a review. |
| Operational targets/accessibility | Not comprehensively measured/audited; see gaps below. |

## 3. What is implemented

### Core native application

- React, Vite, TypeScript single-page application with workspace/project navigation.
- FastAPI API, SQLAlchemy entities, PostgreSQL database, Alembic migrations, health and readiness endpoints, request IDs/logging.
- Registration/sign-in, Argon2 password hashes, opaque HTTP-only sessions with only a hash stored in the database, cookie/origin protections, logout.
- Workspace creation and membership. Roles: owner, admin, member, viewer. Viewers can read but cannot write collaboration records. Admin/member management is restricted; owner protections are enforced.
- Secure one-time workspace invitations: token hashes stored in DB, 7-day expiry, email matching on acceptance, list/resend/revoke/accept flows. Without Resend, the owner copies and shares the invite link.
- Projects with workspace-scoped CRUD and project overview derived from actual tasks/decisions.
- Tasks with status, priority, due date, labels, workspace-member assignee, same-project dependencies, history, comments, delete protection when depended on, audit events, mentions, and notifications.
- Knowledge Hub with native notes and PDF/DOCX/Markdown/TXT import, text extraction, project/category/tags, versions, comments, downloads, and lexical search. PostgreSQL fallback supports up to 5 MiB; configured R2 supports up to 50 MiB. OCR and resumable uploads are absent.
- Decision records with reasoning, alternatives, status, owner/date, linked document/task/URL evidence, and history.
- Activity timeline filtered to data the member may read.
- Persistent workspace channels/messages, authenticated WebSocket updates, polling fallback, and @email teammate mentions. Real-time fan-out is in-process; multi-instance pub/sub is not implemented.
- Notification feed for task assignment/comments/mentions and chat activity as implemented by the current notification rules.

### AI, memory, retrieval, and actions

- Shared persistent AI conversation per workspace, optional project scope, and reusable workspace/project memory.
- Assistant context can use native projects, tasks, documents, decisions, saved memory, Telegram messages, and *previously retrieved* MCP context. Replies include citations and a structured evidence breakdown.
- Starter actions: onboarding brief, summarize open work, and draft project update.
- Editable, cited AI task drafts; creating selected tasks is a separate explicit native action. Assistant chat does not execute tools or mutate the project on its own.
- Native knowledge search is lexical. “Ask AI from excerpts” explicitly sends up to eight matched passages to the configured provider; ordinary document search stays local.
- Optional server-side reasoning adapters: OpenAI Responses, Anthropic Messages, Google Gemini, Groq Responses, xAI Responses, and Cloudflare Workers AI. Adapters are mock/contract tested; the active account/model must have quota for a real answer. Gemini is the intended free default where configured; Cloudflare’s free allocation is quota-limited. Do not describe any provider as unlimited.
- GitHub issue creation uses an explicit reviewed action flow. It permits the discovered `create_issue` tool, binds approval to a canonical payload hash, adds an idempotency reference, searches/reconciles before retry, and only reports success after a confirmed result. Its automated end-to-end tests use a local MCP test server.
- Evidence passed to a model is bounded (currently about 100,000 characters, roughly 25,000 English tokens depending on content). A model’s advertised context window is not the same as the application’s retrieval budget.

### Integrations — distinguish how each one works

- **GitHub MCP:** fixed endpoint `https://api.githubcopilot.com/mcp/`, Streamable HTTP, handshake and tool discovery. For public repository understanding, the backend also has a GitHub REST path for metadata, README, tree, and selected source/config files; the latest fix added anonymous public reads so a narrow/restricted PAT does not block public repository retrieval. Private repo reads need appropriate fine-grained metadata/content permissions. Issue/PR search and the reviewed issue write have their own permissions.
- **Slack MCP:** fixed Slack MCP endpoint with registered-app OAuth, hashed one-use state, role checks, encrypted token-at-rest, tool discovery, reconnect/disconnect/revocation. Automated OAuth path is mocked. Live use requires a Slack app, allowed user scopes, client ID/secret, correct HTTPS callback, and a live workspace. Do not paste a Slack client secret into chat.
- **Telegram:** this is an official Telegram Bot API webhook integration, **not MCP**. The bot discovers a group only after an eligible new message arrives; a workspace member explicitly enables and associates the group. Telegram Bot API does not provide old group history to this bot. Privacy mode/group permissions affect which new messages are delivered.
- **GitHub context search vs AI Assistant:** first use **Integrations → Ask across connected sources / Gather context** to retrieve and save source-linked records. The **AI Assistant** grounds itself in native records and previously retrieved GitHub context; it is not itself a live arbitrary GitHub repository browser. This distinction explains why typing “read the README for vinay-hosur/Sahakarya” into Assistant can say README evidence is missing until repository evidence is gathered first.

## 4. Recent user-reported issue and shipped fixes

The review flow showed “Workspace not found”/no evidence while trying to ask about `vinay-hosur/Sahakarya`; the Assistant said no README was present. The product workflow should be:

1. In **Integrations**, connect/verify GitHub with a suitably scoped token when needed.
2. In **Ask across connected sources**, request the public repo/README and click **Gather context**. Confirm results have source links.
3. Open **Ask your workspace**, choose the relevant workspace/project and configured AI model, then ask it to summarize the *retrieved* repository context and cite the source.

Recent code changes on the current branch include:

The restoration includes the earlier local implementations of invitation/chat and public GitHub repository retrieval, while retaining the Descope auth and outbound-connection support added on GitHub `main`. Older branch commits included fixes for invitation/chat and GitHub context handling; verify those flows with the current configuration rather than relying on historical commit notes.

These improve the observed failure path, but they do not guarantee every GitHub query will return evidence: verify the deployed revision, workspace membership, integration state, repository visibility/permissions, query, source result, and AI quota independently.

## 5. Current architecture and code map

```text
Browser (React/Vite/TypeScript)
   │ same-origin REST + cookie; WebSocket for chat
   ▼
Cloudflare Pages Functions proxy (deployment) / Nginx (Docker demo)
   ▼
FastAPI modular monolith
   ├─ authentication + workspace/role authorization
   ├─ native project/task/document/decision/chat services
   ├─ integration and context retrieval (MCP/API)
   ├─ grounded reasoning adapters
   └─ typed reviewed-action executor
   ▼
PostgreSQL (local PostgreSQL 17 / Neon deployed)
```

Secrets and MCP/provider calls stay on the server. PostgreSQL is the persistence source of truth; Alembic migrations are forward-only and authoritative.

| Location | Responsibility |
| --- | --- |
| `backend/app/main.py` | FastAPI setup, routers/middleware/health. |
| `backend/app/api/v1/` | `auth`, `workspaces`, `members`, `projects`, `tasks`, `documents`, `decisions`, `activity`, `notifications`, `chat`, `integrations`, `telegram`, `requests`, `assistant`, `intelligence`, `actions`, `meta`. |
| `backend/app/core/` | Settings, security/encryption, request context and shared app configuration. |
| `backend/app/db/` | SQLAlchemy database/session base. |
| `backend/app/models/entities.py` | ORM models for users/sessions/workspaces, native records, integrations, chat, context, proposals/executions, memories and audit events. |
| `backend/app/services/context_retrieval.py` | MCP tool discovery/read filtering, normalization, bounded source retrieval/provenance. |
| `backend/app/services/reasoning.py` | AI provider calls, bounded context, structured output and citation validation. |
| `backend/app/services/file_storage.py` | PostgreSQL fallback and optional S3-compatible/R2 file storage. |
| `backend/app/services/notifications.py` | Notification rules/delivery records. |
| `backend/tests/` | API/service tests with DB fixtures, mocked providers, and local MCP server tests. |
| `frontend/src/App.tsx` | Hash-routed SPA shell/workspace selector. |
| `frontend/src/api.ts` | Browser API client. |
| `frontend/src/` | `WorkspaceOverview`, `ProjectOverview`, `ProjectTasks`, `KnowledgeHub`, `DecisionBoard`, `ActivityTimeline`, `WorkspaceMembers`, `ChatPanel`, `AssistantPanel`, `WorkspaceSearch`, `TelegramIntegration`, styles and app entry. |
| `frontend/functions/` | Cloudflare Pages Functions proxy for `/api/*` and `/health/*`. |
| `backend/alembic/` | Forward-only schema migrations. |
| `render.yaml`, `docker-compose.yml` | Free-host blueprint and local container stack. |

**Important architecture limitation:** there is not yet a standalone provider-neutral `connectors/` package. GitHub/Slack lifecycle is concentrated in `api/v1/integrations.py`; retrieval/action modules call MCP logic directly. Keep the current behavior stable while extracting a common connector lifecycle in a future phase.

## 6. Planned work and priority order

Use [`TASK_TRACKER.md`](TASK_TRACKER.md) as the detailed checklist; statuses there are dated 27 Nov 2026 and need reconciliation against code before treating them as current.

### P0 — make the review/demo path reliable

1. Check latest local and deployed SHA; this branch restores the local Limitless feature set on top of GitHub `main`. Confirm Pages and Render have built the pushed restoration SHA and migrations finished.
2. With the actual review workspace, confirm registration/sign-in, invite acceptance, two-person chat persistence, member visibility, native task, and notifications.
3. Connect the real Telegram bot/group and test only a newly sent message after explicit group enable/association.
4. Gather GitHub evidence from the public `vinay-hosur/Sahakarya` repository using Integrations, inspect the cited source URL, then ask the Assistant about it.
5. Confirm at least one configured model returns a real response. If quota fails, show the evidence retrieval as a separate functioning step and report model quota failure honestly.
6. Rehearse fallback using native Knowledge/Tasks/Decisions records if an external provider is asleep/unavailable.

### P1 — finish safety and external integration verification

- Finish P5-02: revalidate actor/workspace permissions immediately before action execution and make any edit invalidate approval/hash.
- Run live GitHub repository read and (only in a safe test repo) explicit issue creation; save source and created issue URLs in a current report.
- Configure and live-test Slack OAuth, approved scopes, permitted channel search, disconnect/revoke. Keep Slack results excluded if live authorization is not verified.
- Complete project-scoped membership/authorization if projects need independent members.
- Add execution history UI for succeeded/failed/unknown with external result and actor.
- Add production rate limits, safe error/usage monitoring, data export/backup and a rehearsed recovery procedure.
- Reconcile README, TASK_TRACKER, and TEST_REPORT with the current commit and actual deployed provider configuration.

### P2 — complete the broader platform direction

- Define one provider-neutral source/context contract for native, GitHub, Slack, Telegram.
- Add versioned embedding interface and evaluate pgvector support; implement permission-filtered hybrid lexical/semantic retrieval and retrieval-quality tests before claiming semantic search.
- Extract a provider-neutral MCP connector lifecycle (connect, discover, health, disconnect, retry, timeouts, schemas, errors).
- Search native + GitHub + Slack in one request only after permission filtering is correct and demonstrated.
- Build safe declarative workflows: triggers/conditions/typed actions, approval policy, idempotent execution/retry, audit and execution history. No arbitrary code or generic HTTP execution.
- Consider document deletion/version restore, decision comments, workspace ownership transfer only with an explicit policy; resumable uploads, OCR, and multi-instance chat pub/sub are separate infrastructure/product work.

## 7. Verification status and limits

For this restoration, local verification completed on 29 November 2026: **75 backend tests passed**, Ruff passed, frontend lint passed, and frontend production build passed. A local smoke check also confirmed registration, authenticated session, and workspace listing against SQLite. Tests use mocks/local MCP servers for provider-sensitive paths; the smoke check does not verify live integrations.

The prior deployment report records these historical URLs:

- Web UI: [https://sahakarya.pages.dev](https://sahakarya.pages.dev)
- API: [https://sahakarya-api.onrender.com](https://sahakarya-api.onrender.com)
- Health: `https://sahakarya-api.onrender.com/health/ready`

Commit `e517587` is deployed on Render. The Cloudflare Pages production bundle matches the local build, its `/api/v1/meta` proxy reaches the API, and Render `/health/ready` reports ready with the database available. Live API metadata reports Gemini (`gemini-3.1-flash-lite`) and xAI (`grok-4.3`) configured, Descope auth enabled, and Slack OAuth configured. Descope outbound connections are not configured; R2 storage and invitation email are also not configured. A Neon project exists in the account, but the deployed `DATABASE_URL` target has not been verified, so do not claim production is using Neon until that is confirmed in Render. Render Free may sleep and wake slowly; Neon/Cloudflare/model quotas are independent.

Live GitHub, Slack OAuth, Telegram bot delivery, R2, Resend email, and successful current model synthesis require real account configuration and have not all been demonstrated end-to-end. A GitHub MCP “Verified” badge is only handshake/tool discovery. Automated test success is not a live integration smoke test.

## 8. Run locally

Requirements listed by the README: Node.js 20.19+ (or 22.12+), Python 3.12+, `uv`, and Docker Desktop running PostgreSQL.

Do **not** overwrite an existing private `.env`. If setting up on another machine, create a local `.env` from the example and fill only the developer's own values. Never copy secrets into source, prompts, screenshots, `VITE_` variables, or commits.

```powershell
# From repository root; start Docker Desktop first.
docker compose up -d db

# Terminal 1: backend
Set-Location backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2: frontend, from repository root
Set-Location frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The API docs are `http://localhost:8000/docs`; check `/health/live` (process) and `/health/ready` (database readiness). Full containerized demo: from the root use `docker compose up --build -d`, then visit `http://localhost:8080`; logs: `docker compose logs -f api`; stop: `docker compose down` (named database volume remains).

### Tests and checks

```powershell
Set-Location backend
uv run pytest
uv run ruff check app tests
uv run ruff format --check app tests

Set-Location ..\frontend
npm run lint
npm run build
```

## 9. Deployment and environment configuration

The free deployment plan is Render Free API + Neon Free PostgreSQL + Cloudflare Pages UI/proxy. Follow [`DEPLOYMENT.md`](DEPLOYMENT.md); do not assume a free tier is unlimited or suitable for an always-on production SLA.

Environment **variable names only** (values belong in the provider's private environment/secret settings):

- Database/app: `DATABASE_URL`, `APP_ENV`, `LOG_LEVEL`, `CORS_ORIGINS`, `PUBLIC_APP_URL`, `PUBLIC_API_URL`, `SESSION_COOKIE_SECURE`.
- Encryption: `INTEGRATION_ENCRYPTION_KEY` (must stay stable while encrypted integration tokens exist).
- AI: `OPENAI_API_KEY`, `OPENAI_MODEL`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY`, `GROQ_MODEL`, `XAI_API_KEY`, `XAI_MODEL`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_MODEL`, `DEFAULT_REASONING_PROVIDER`, provider timeouts.
- Slack OAuth: `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `SLACK_REDIRECT_URI`, `SLACK_FRONTEND_URL`, `SLACK_USER_SCOPES`.
- Optional: R2 `FILE_STORAGE_ENDPOINT`, `FILE_STORAGE_BUCKET`, `FILE_STORAGE_ACCESS_KEY_ID`, `FILE_STORAGE_SECRET_ACCESS_KEY`; email `RESEND_API_KEY`, `INVITATION_FROM_EMAIL`.
- Cloudflare Pages UI build/proxy: `API_BASE_URL`.
- GitHub and Telegram credentials are submitted through SAHAKARYA Integrations and encrypted in the database; do not configure them as frontend build values.

The local `.env` is present in this workspace and may contain live credentials. **Do not open it to copy values; do not send those values to the friend or to another Codex.** The checked-in `.env.example` contains development defaults and blank optional secrets. If a secret was ever posted to chat, committed, or otherwise exposed, rotate it in its provider and reconnect the integration.

## 10. Practical review script

1. Sign in and show workspace/project overview.
2. Invite a second account, accept as the matching email, open a workspace channel in both sessions, send a message, refresh, and show persisted history. Create a task, assign/mention the teammate, and show the notification.
3. Add one short Knowledge note and one Decision so the native app can be shown without external service dependency.
4. Connect Telegram; add the bot to a test group, send a new message, enable/associate the discovered group, then search/ask for that new message. Do not expect old messages to sync.
5. In Integrations, gather a GitHub README/repository question and verify its source URL. Then ask the Assistant to summarize that gathered context and cite it.
6. Show the AI evidence breakdown and memory. If provider usage is exhausted, show the retrieved sources and identify inference generation as unavailable; do not present a fabricated answer.
7. If demonstrating a GitHub write, use a disposable test repository, inspect the exact issue title/body/source citations and hash, approve manually, then verify the returned issue URL in GitHub.

## 11. Instructions for the next Codex/developer

Paste this as the first task after granting repository access:

> Read `DEVELOPER_HANDOFF.md`, `README.md`, `LIMITLESS_SAHAKARYA_SRS_Implementation_Blueprint.docx`, `ARCHITECTURE.md`, `TASK_TRACKER.md`, `TEST_REPORT.md`, and the code paths relevant to the requested change. First confirm current branch/SHA, working tree, deployment revision, and current test status. Preserve existing changes and the three supplied pitch/video files. Never inspect, print, commit, or request the values in `.env`; use `.env.example` for variable names and ask me to configure secrets directly in provider dashboards when needed. Update the tracker and test report with dated, evidence-backed results. Keep mocked tests and live account checks clearly separate. Follow the SRS trust rules: workspace authorization, source citations, strict typed proposals, explicit approval and payload hash for external writes, idempotent reconciliation, and honest unknown/error states. Implement the next user-requested vertical slice end-to-end, run the relevant checks, and report changed files, test commands/results, deployment status, and remaining blockers. Do not claim a feature or integration works live without a real smoke test.

## 12. Working tree caution

At handoff, the following supplied files were untracked in the local repository; keep and preserve them unless the owner explicitly asks otherwise:

- `LIMITLESS_SAHAKARYA_SRS_Implementation_Blueprint.docx`
- `LIMITLESS_Track1.pptx`
- `SAHAKARYA_LIMITLESS_wHACKiest26.mp4`

This handoff file is being added for continuity. Before pushing it, check `.gitignore` and `git status`; never include `.env`, generated credentials, account exports, or private invite links.
