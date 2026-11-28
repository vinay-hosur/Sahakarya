import { AuthProvider, Descope, useDescope, useSession } from '@descope/react-sdk'
import type { ReactNode } from 'react'

export const descopeProjectId = (import.meta.env.VITE_DESCOPE_PROJECT_ID || '').trim()
export const descopeFlowId = (import.meta.env.VITE_DESCOPE_FLOW_ID || 'sahakarya-sign-up-or-in').trim()
export const githubOutboundAppId = (import.meta.env.VITE_DESCOPE_GITHUB_OUTBOUND_APP_ID || 'github').trim()
export const slackOutboundAppId = (import.meta.env.VITE_DESCOPE_SLACK_OUTBOUND_APP_ID || 'slack').trim()

export function DescopeApplicationProvider({ children }: { children: ReactNode }) {
  return <AuthProvider projectId={descopeProjectId}>{children}</AuthProvider>
}

export function DescopeSignIn({
  onError,
  onSuccess,
}: {
  onError: (message: string) => void
  onSuccess: () => void
}) {
  const redirectUrl = `${window.location.origin}${window.location.pathname}${window.location.search}${window.location.hash}`
  return (
    <Descope
      flowId={descopeFlowId}
      redirectUrl={redirectUrl}
      onSuccess={onSuccess}
      onError={(event) => onError(event.detail.errorDescription || 'Descope could not complete sign-in.')}
    />
  )
}

export function DescopeRuntime({
  children,
}: {
  children: (runtime: {
    sessionToken: string
    sessionLoading: boolean
    logout: () => Promise<void>
    connectOutbound: (appId: string, redirectUrl: string) => Promise<void>
  }) => ReactNode
}) {
  const { sessionToken, isSessionLoading } = useSession()
  const sdk = useDescope()

  return children({
    sessionToken,
    sessionLoading: isSessionLoading,
    logout: async () => {
      await sdk.logout()
    },
    connectOutbound: async (appId, redirectUrl) => {
      const result = await sdk.outbound.connect(appId, { redirectUrl })
      if (!result.ok) throw new Error('Descope could not start this provider connection.')
    },
  })
}
