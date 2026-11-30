import { AuthProvider, useDescope } from '@descope/react-sdk'
import App from './App'

const descopeProjectId = (import.meta.env.VITE_DESCOPE_PROJECT_ID || '').trim()

function DescopeApp() {
  const { logout } = useDescope()
  return <App descopeEnabled descopeLogout={logout} />
}

export default function AuthRoot() {
  if (!descopeProjectId) return <App />
  return (
    <AuthProvider projectId={descopeProjectId}>
      <DescopeApp />
    </AuthProvider>
  )
}
