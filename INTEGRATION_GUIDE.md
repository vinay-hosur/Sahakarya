# Integration setup

SAHAKARYA only connects providers present in the backend allowlist. The catalog shows each adapter's auth method, fixed endpoint, read capabilities, and verification behavior. It never accepts an arbitrary MCP endpoint. Retrieved content keeps provider and source links; only allowlisted read tools are callable, and external writes remain in the reviewed action flow.

## Descope authentication and Outbound Apps

Descope sign-in and Descope Outbound Apps are separate features. Sign-in establishes the SAHAKARYA user session. An Outbound App separately stores that user's provider authorization. SAHAKARYA uses the supported Descope management method `list_apps_with_user_token` to check connected app IDs, then maps them through the server-side GitHub/Slack registry. Only mapped adapters can fetch a provider token. Unknown connected apps appear as **Unsupported adapter**; their IDs and tokens are not sent to the UI.

See Descope's [Outbound Apps token and connection status documentation](https://docs.descope.com/identity-federation/outbound-apps/using-outbound-apps). The management key stays on the backend. Provider tokens remain in Descope and are fetched server-side for a fixed endpoint. They are not returned to the browser or written to SAHAKARYA logs.

Configure these variables on the backend only:

```dotenv
DESCOPE_PROJECT_ID=your-public-project-id
DESCOPE_MANAGEMENT_KEY=your-private-management-key
DESCOPE_GITHUB_OUTBOUND_APP_ID=github
DESCOPE_SLACK_OUTBOUND_APP_ID=slack
```

Create the GitHub and Slack Outbound Apps in the same Descope project. Their app IDs must match the backend values above (defaults: `github` and `slack`). Configure the provider callback/redirect origin to the public frontend origin if the Outbound App setup requires it. Give the management key the permissions needed to list a user's connected Outbound Apps, fetch their token, and remove a token when the user disconnects. Never put this key in Cloudflare Pages, a `VITE_` variable, chat, or source control.

The UI reports **Not connected** when the current Descope user has not consented, **Connected in Descope** before SAHAKARYA verifies the adapter, **Verified** after MCP handshake and capability discovery, and **Setup incomplete** or a sanitized actionable error for missing/invalid backend configuration. A successful Descope app connection alone does not mark the provider verified. If Descope does not show a token after the connect flow, complete provider consent and retry. A bad management key, missing consent, and provider token rejection have separate messages.

## Encryption key for locally stored credentials

GitHub PAT, Slack OAuth fallback, and Telegram Bot API credentials are encrypted with Fernet before storage. Configure `INTEGRATION_ENCRYPTION_KEY` in the API environment before submitting credentials. The UI disables credential submission when the key is missing or invalid, and the API rejects it safely as well. Generate a key from `backend`:

```powershell
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep the key stable. Changing or losing it makes existing encrypted credentials unreadable; reconnect those integrations after a deliberate rotation. Never commit the key or copy it to a frontend environment.

## GitHub

The GitHub adapter uses the fixed endpoint `https://api.githubcopilot.com/mcp/` over Streamable HTTP. It performs MCP initialization and requires a non-empty discovered tool list before showing **Verified**. Context reads are fixed to safe repository APIs plus discovered, allowlisted read-only MCP search tools. Issue creation is a separate reviewed action that is never called from a prompt without explicit approval.

Create a fine-grained PAT and select only the repository or repositories the team needs. Grant the least privilege that matches the use:

- **Metadata: Read-only** for private repository metadata.
- **Contents: Read-only** for private README, tree, and source-file reads.
- **Issues: Read-only** only when issue search is needed.
- **Pull requests: Read-only** only when pull request search is needed.
- **Issues: Read and write** only for the separate, explicitly approved issue creation flow.

Public repository README/tree reads can use GitHub's anonymous API. The GitHub token is entered only in **Integrations**; never paste it into an assistant prompt, screenshot, source file, or log. Organization-owned repositories may require organization approval. If connection fails, the UI distinguishes invalid/expired tokens, missing permissions or organization approval, and temporary network failures. A failed MCP check does not claim the connector is verified.

## Slack

Slack connects either through a Descope Outbound App (when Descope auth and management are configured) or through registered-app user OAuth when Descope auth is not enabled. For OAuth, register `https://<public-app-origin>/api/v1/integrations/slack/oauth/callback` exactly in the Slack app. Configure the backend values and restart the API:

```dotenv
SLACK_CLIENT_ID=...
SLACK_CLIENT_SECRET=...
SLACK_REDIRECT_URI=https://<public-app-origin>/api/v1/integrations/slack/oauth/callback
SLACK_FRONTEND_URL=https://<public-app-origin>
SLACK_USER_SCOPES=search:read.public,search:read.private,search:read.mpim,search:read.im,channels:history,groups:history,mpim:history,im:history
```

Only request scopes allowed by the Slack app and needed by the team. OAuth uses one-time state; the exchanged user token is encrypted at rest and revoked on disconnect. The fixed Slack MCP endpoint is `https://mcp.slack.com/mcp`. A live connection still needs a real Slack app and consenting test workspace.

## Telegram

Telegram uses the official Bot API webhook, not Descope OAuth or MCP. In BotFather, create a bot with `/newbot` and copy its token directly into the Telegram card in **Integrations**. SAHAKARYA calls `getMe`, sets the webhook, and verifies the registered URL with `getWebhookInfo` before saving the encrypted token.

For production, configure `PUBLIC_API_URL` to the API's public HTTPS origin, for example `https://sahakarya-api.onrender.com`. Use the real Render API hostname with a valid public TLS certificate; localhost, private IPs, and API paths are rejected. The API must be reachable by Telegram over HTTPS.

Add the bot to the intended group. If it needs to receive ordinary messages, open BotFather, run `/setprivacy`, choose the bot, and disable privacy mode. Group permissions still apply. Send a new message to discover the group, then explicitly enable it and select workspace-wide or project scope. Paused or pending groups do not contribute evidence. New messages from enabled groups are indexed with their source metadata and can be retrieved by the existing assistant evidence path. Telegram's Bot API does not provide historical group-message sync.

## Verification boundary

Automated checks use mocked Descope calls, local MCP servers, and a mocked Telegram Bot API. They verify secret-free errors, capability discovery, webhook registration/verification, group enable/pause and association, duplicate update handling, disconnect cleanup, and source evidence. This does not constitute a live GitHub, Slack, Descope, or Telegram account smoke test. Never create a real GitHub issue as a test without the repository owner's explicit request.
