export const descopeProjectId = (import.meta.env.VITE_DESCOPE_PROJECT_ID || '').trim()
export const descopeFlowId = (import.meta.env.VITE_DESCOPE_FLOW_ID || 'sahakarya-sign-up-or-in').trim()
export const descopeAuthEnabled = (import.meta.env.VITE_ENABLE_DESCOPE_AUTH || '').trim().toLowerCase() === 'true'
