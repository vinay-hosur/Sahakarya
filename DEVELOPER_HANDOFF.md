# SAHAKARYA developer handoff

**Snapshot date:** 2026-11-29
**Repository:** [vinay-hosur/Sahakarya](https://github.com/vinay-hosur/Sahakarya) (public)
**Team:** LIMITLESS — Vinay Hosur (lead), Shashank Yende
**Product:** SAHAKARYA — “Connecting Context. Enabling Action.”

This document is the continuation brief for a developer or Codex session that has no prior conversation context. It describes the product specification, current code, completed work, validation evidence, deployment state, and remaining work. Exposed Descope and Google API keys were rotated on 2026-11-29; never reuse values from older screenshots.

## 1. Read these first

1. [The full SRS and implementation blueprint](LIMITLESS_SAHAKARYA_SRS_Implementation_Blueprint.docx) is the original detailed product specification. It records the 2026 wHACKiest track, functional and non-functional requirements, use cases, architecture, security, testing, and proposed implementation phases.
2. [README.md](README.md) has local setup and the native product walkthrough.
3. [ARCHITECTURE.md](ARCHITECTURE.md) and [DECISIONS.md](DECISIONS.md) explain the code boundaries and implementation decisions.
4. [API_DOCUMENTATION.md](API_DOCUMENTATION.md) lists the API contract.
5. [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md) documents GitHub, Slack, Telegram, and optional services.
6. [DEPLOYMENT.md](DEPLOYMENT.md) is the current free Render demo deployment guide.
7. [PRODUCT_ROADMAP.md](PRODUCT_ROADMAP.md) and [TASK_TRACKER.md](TASK_TRACKER.md) contain planned work and implementation status.
8. [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md) and [TEST_REPORT.md](TEST_REPORT.md) are historical snapshots. The latest test report covers revision a2d46c6, not the later Descope, privacy, and deployment commits; do not assume it validates current HEAD.

The repository also contains the original 8-slide track deck, LIMITLESS_Track1.pptx, and the supplied presentation video, SAHAKARYA_LIMITLESS_wHACKiest26.mp4. The video is stored through Git LFS.

## 2. Product purpose and MVP

SAHAKARYA is a team collaboration workspace for projects, tasks, knowledge documents, decisions, and shared activity. Its differentiator is a permission-aware context layer that retrieves relevant information from native workspace data and connected tools, helps people understand that context, and turns approved insight into an action.

The intended workflow is:

1. A signed-in user selects a workspace/project and authorizes a supported source.
2. The backend retrieves bounded, permission-filtered, source-labelled context.
3. AI answers from that evidence and reports citations, uncertainty, unknowns, or conflicts.
4. For an action, SAHAKARYA builds a typed proposal and shows the exact target and payload.
5. A person edits and explicitly approves the proposal.
6. Deterministic backend code checks authorization and executes the allowlisted operation.
7. The result, actor, evidence, and status are recorded for audit and shown to the user.

The SRS calls for a focused cross-tool vertical slice, not an autonomous agent. External systems remain the source of truth. The product must not silently perform externally visible or destructive actions. Workspace/project isolation, least privilege, bounded retrieval, human approval, idempotency, and honest failure states are core requirements.

### SRS traceability snapshot

The complete requirements and acceptance criteria remain in the SRS. Current status:

| SRS area / IDs | Status in current code |
| --- | --- |
| FR-001–003: workspace creation, membership, authentication | Native workspaces and membership exist. Descope sign-in is integrated with the existing backend session and workspace checks. The deployed login UI loaded, but the complete live sign-in path still needs a smoke test. |
| FR-004–006: connect, protect credentials, test connection | GitHub and Slack connection paths and MCP initialization/tool discovery exist. Descope Outbound Apps are wired in code/config. Live account authorization and deployed management-key configuration remain unverified. |
| FR-007–012: retrieve, attribute, filter, compact, answer, cite | Native retrieval and GitHub context are supported with source references and workspace scoping. The assistant returns evidence assessments and citations. Slack is not yet unified into the assistant retrieval path. |
| FR-013–018: typed proposal, preview, approval, execution, duplicate prevention, feedback | Cited task proposals and explicit native task creation exist. GitHub issue writes use an approval/hash/idempotency flow. The external write path is verified against a local MCP test server, not a real GitHub account. |
| FR-019–020: audit and honest errors | Audit/activity records, request IDs, structured logs, provider timeouts, sanitized provider errors, and explicit action states exist. Complete execution-history UI and production monitoring remain open. |
| FR-021–026: demo, connector management, project scoping, history, usage limits, extensibility | Native workflows work without external credentials, but no seeded demo workspace is shipped. Shared chat persists; connector disconnect/reconnect and project scoping exist. Retrieval/token bounds and reported token usage exist, but no configurable per-user quota or general provider-neutral connector lifecycle exists. |

SRS non-functional priorities are met to differing degrees. Role checks, secret isolation, audit records, typed schemas, bounded provider context, health/readiness, and request IDs are implemented. Performance targets, accessibility review, distributed throttling, production backups, and operational alerting still need measured verification.

## 3. What has been implemented

### Native collaboration

- Authenticated workspaces and private workspace ownership.
- Workspace roles: owner, admin, member, and viewer. Viewers can read; writes and member administration are role-checked. Owners control invitations and elevated roles.
- Projects and tasks with status, priority, due dates, assignees, labels, dependencies, immutable history, comments, and activity records.
- Project overview metrics for task state, due dates, blockers, priority, and recent decisions.
- Knowledge Hub for versioned documents, comments, tags/categories, project association, PDF/DOCX/Markdown/TXT import, downloads, and lexical chunk search.
- Decision records with rationale, alternatives, status, evidence links, and history.
- Workspace chat, mentions, notifications, and an activity timeline. Chat uses authenticated WebSockets with polling fallback; live fan-out is single-process.
- Secure invitation links with hashed single-use tokens and expiry. Resend email is optional; without it, the owner shares the link manually.

### AI, context, and actions

- Persistent shared assistant conversation, workspace/project memory, project selection, and guided starters for onboarding, open work, and project updates.
- Grounded reasoning adapters for OpenAI, Anthropic, Gemini, Groq, xAI, and Cloudflare Workers AI. Provider secrets stay on the backend.
- Structured assessment separates sourced facts, interpretations, recommendations, unknowns, and conflicts. Citations are validated against retrieved records. If lexical retrieval has no relevant native evidence, the assistant can ask a follow-up without calling the model.
- Task suggestions are schema-constrained, cited, editable, bounded, and never create records without an explicit user action.
- GitHub issue creation is a separate reviewed action. Approval is bound to the exact payload hash; the executor uses a unique action reference and reconciliation before retrying an uncertain write.
- GitHub repository count/list and repository understanding are implemented. Slack has a registered-app OAuth path and MCP discovery. Telegram bot/webhook, group association, and message retrieval are implemented.
- The MCP “Verified” state means initialization and tool discovery succeeded. It does not prove every provider operation or write will succeed.

### Privacy and token-cost work

- The assistant does not receive GitHub source files or README excerpts by default. Default repository insight uses metadata and compact structure information.
- In the Integrations workbench, a per-request consent checkbox is required before README text, code-search results, and up to three selected source/config excerpts can be sent to the chosen provider. Viewers cannot opt into source disclosure.
- Opted-in source excerpts are not retained in saved workspace evidence or fed into the shared assistant. A migration redacts previously cached GitHub source text and removes its derived embeddings; saved assistant responses that cited source text were also redacted.
- Retrieval is capped at six evidence records, 1,800 characters per record, and 12,000 evidence characters total. At most two recent conversation messages of 400 characters each are sent. Generated answers are capped at 900 tokens and task proposals at 1,000 tokens. These are application bounds, not exact billing-token guarantees.
- Provider-reported usage is persisted/displayed when available. Missing evidence, citation mismatches, timeouts, and provider quota errors are surfaced rather than presented as successful answers.

Stakeholder feedback on privacy, hallucinations, and excessive token use is addressed in the implementation design, but still needs live-provider evaluation and user testing. Opt-in source excerpts are sent to the selected model provider for that request; keep this trade-off explicit in the UI.

## 4. Architecture and repository map

The application is a modular monolith:

- frontend/: React, Vite, TypeScript. App navigation, workspace panels, Descope sign-in runtime, collaboration, and AI UI.
- backend/: FastAPI, SQLAlchemy, Pydantic, PostgreSQL, Alembic, MCP client, auth, retrieval, reasoning, files, notifications, actions, and integrations.
- backend/app/api/v1/: versioned API routes for auth, workspaces, members, projects, tasks, documents, decisions, activity, chat, assistant, integrations, Telegram, notifications, and actions.
- backend/app/core/: environment configuration, Descope validation/management, request context, and encrypted connector credential handling.
- backend/alembic/versions/: ordered schema migrations. The API container applies migrations before Uvicorn starts.
- render.yaml: current Render Blueprint for API, static site, and database.
- docker-compose.yml: local PostgreSQL/API/frontend full stack.
- LIMITLESS_SAHAKARYA_SRS_Implementation_Blueprint.docx: full specification; presentation assets are checked in alongside it.

Persistence is PostgreSQL. Uploaded file bytes use R2 when configured; otherwise the legacy PostgreSQL path supports small files up to 5 MiB. R2 supports files up to 50 MiB, but uploads are single-request and not resumable. Semantic/vector search is not implemented; current document retrieval is lexical.

## 5. Local development

Requirements: Node 20.19+ or 22.12+, Python 3.12+, uv, and Docker Desktop with its Engine running.

For a fresh clone, copy .env.example to .env only if .env does not already exist. Never overwrite a working local .env or commit it.

- Local database: from the repository root, run **docker compose up -d db**.
- Backend setup: from backend, run **uv sync**, then **uv run alembic upgrade head**.
- Backend server: from backend, run **uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000**.
- Frontend setup: from frontend, run **npm ci**, then **npm run dev**. Open http://localhost:5173.
- Full Docker stack: from the repository root, run **docker compose up --build -d**. Open http://localhost:8080.
- Health: /health/live is liveness; /health/ready checks database readiness.
- API docs: /docs on the API host.

The root .env is ignored by Git. A fresh developer must use their own secrets; the original developer machine's local .env is not included in the repository.

## 6. Current deployment and database state

- Public app: https://sahakarya-web.onrender.com
- API: https://sahakarya-api-ewnx.onrender.com
- API readiness: https://sahakarya-api-ewnx.onrender.com/health/ready
- The Render Free database was provisioned and the application reached ready after its Alembic startup migration. This completes demo database setup, not a durable production database plan.
- Render Free Postgres is 1 GB and expires 30 days after creation, then has a 14-day recovery window. Export important data and migrate to a durable service before expiry.
- Render Free web services sleep after 15 minutes idle and have cold starts. No paid plan was selected.
- Cloudflare Pages was not provisioned; the static UI is served by Render.
- The Render Blueprint now points at this owner repository, but verify the live Render dashboard attachment before a future sync. Both services use manual deployment.
- The live login page loaded and the API readiness check returned 200. No full account sign-in or live third-party action was completed during this handoff.

### Secrets and provider setup still pending

The rotated Descope management key is in the original developer's local ignored .env only; it is not in this repository or on the new developer's machine. It has not been transferred into Render.

Before relying on the deployed authentication/integration flow:

1. Set DESCOPE_MANAGEMENT_KEY in the API service's Render secret settings from the owner's password manager/local secret store; never put it in frontend variables or Git.
2. Confirm the Descope sign-in flow, approved app domain, GitHub Outbound App redirect, and Slack Outbound App redirect.
3. Sign in with a test user, then verify GitHub/Slack token retrieval and permission boundaries.

Before expecting AI responses, configure OPENAI_API_KEY for the current openai provider, or configure another supported provider and set the backend provider selector accordingly. No provider secret is included in render.yaml.

The displayed Google API keys were rotated in Google Cloud/AI Studio and the exposed versions were invalidated. Replacement keys remain in the provider consoles and are not configured in this application; the app has no GOOGLE_API_KEY, YOUTUBE_API_KEY, or CUSTOM_SEARCH_API_KEY environment variables. The Mongo connection string in the screenshot was excluded because it does not match this PostgreSQL app. No credential values belong in this handoff.

## 7. Recent implementation history

The deployment/auth/privacy work on the current branch includes these commits:

- 7724f2a — integrate Descope authentication and prepare deployment.
- 8f8048b — configure Render for Descope production auth.
- 852f8a1 — improve AI privacy, grounding, and token bounds.
- 8bf36da — prepare production Render Blueprint.
- d329d4f — use free Render plans for demo deployment.
- 2e4704f — fix the secret JWT type import in the auth route.
- ffb37b8 — use the assigned Render API hostname.

This handoff commit aligns the Render manifest and deployment documentation with vinay-hosur/Sahakarya. Use **git log --oneline --decorate** after cloning to inspect the exact remote history. Continue from main or use a short-lived topic branch and a PR if the team wants review before merging.

## 8. Remaining work, in recommended order

### A. Make the hosted path usable

1. Verify Render services are attached to vinay-hosur/Sahakarya and main. If not, reconnect/update the existing Blueprint carefully; do not create duplicate databases or services.
2. Add the Descope management key and a chosen AI provider key through Render's secret settings, then deploy manually.
3. Verify sign-in, session establishment, workspace isolation, GitHub and Slack Outbound Apps, consent behavior, and one safe read against a test workspace.
4. Complete a live GitHub issue smoke test only in a test repository and only after reviewing the exact proposal.
5. Export PostgreSQL and plan migration to a durable service before the free database expiry.

### B. Validate AI privacy and reliability

1. Run the current backend suite, Ruff checks, frontend lint/build, and migration check after the latest auth/privacy changes; update TEST_REPORT.md with the exact commit and scope.
2. Create evaluation fixtures for unsupported claims, contradictory evidence, no evidence, stale facts, citation mismatch, and prompt-injection text inside retrieved sources.
3. Measure token usage for representative small and large workspaces. Keep the current bounds and add provider/request budgets only with observable behavior and useful errors.
4. Test that viewers cannot expose source text, raw code remains opt-in, and opted-in source text never enters persisted evidence/shared memory.
5. Test user-level data deletion/export, workspace membership changes, and invitation lifecycle.

### C. Product and engineering backlog

- Add provider-neutral context/connector interfaces and, if justified, permission-filtered hybrid lexical/vector retrieval with pgvector.
- Add configurable request/token budgets, rate limiting, provider spend visibility, and robust quota behavior.
- Add safe workflow definitions only with allowlisted actions, permissions, approval, idempotency, and an audit trail.
- Add multi-instance chat pub/sub before horizontal scaling.
- Add resumable uploads and OCR if justified; consider document deletion/version restore and decision comments.
- Add production database backups/restore drills, error monitoring, alerting, retention/deletion policy, and authentication recovery/rate-limit controls.
- Run live GitHub, Slack, Telegram, email, and object-storage checks only when service credentials and scopes are configured.

## 9. Test evidence and limitations

TEST_REPORT.md records 72 backend tests, Ruff lint/format, frontend lint/build, and migration SQL checks on revision a2d46c6 (2026-11-27). It also records an earlier Render health check, OpenAPI response, and Cloudflare Pages smoke test. Later commits changed Descope auth, privacy, and deployment configuration; no test report for current code revision ffb37b8 was present at handoff time.

A later Render deployment on the free stack reached API readiness HTTP 200 and ran the database migration at startup. This is a runtime health check, not proof that every route, Descope sign-in, AI provider, or live MCP operation works.

Do not claim a provider integration works live based only on unit tests, mocked responses, MCP discovery, or the UI's Verified status.
