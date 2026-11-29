export const descopeProjectId = (import.meta.env.VITE_DESCOPE_PROJECT_ID || '').trim()
export const descopeFlowId = (import.meta.env.VITE_DESCOPE_FLOW_ID || 'sahakarya-sign-up-or-in').trim()
export const githubOutboundAppId = (
  import.meta.env.VITE_DESCOPE_GITHUB_OUTBOUND_APP_ID || 'github'
).trim()
export const slackOutboundAppId = (
  import.meta.env.VITE_DESCOPE_SLACK_OUTBOUND_APP_ID || 'slack'
).trim()
