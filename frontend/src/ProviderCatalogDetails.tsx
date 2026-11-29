import './ProviderCatalogDetails.css'

export type ProviderCatalogEntry = {
  id: 'github' | 'slack' | 'telegram'
  display_name: string
  auth_method: string
  endpoint: string
  protocol: string
  read_capabilities: string[]
  verification_behavior: string
  status: string
  status_detail: string | null
  descope_connection_status: string
  descope_app_id: string | null
  credential_configured: boolean
  last_checked_at: string | null
  last_error: string | null
  capabilities: Array<{ name: string; title?: string; description?: string }>
}

export type ProviderCatalog = {
  providers: ProviderCatalogEntry[]
  descope_status: string
  descope_detail: string | null
  unsupported_descope_app_count: number
  encryption_status: string
  encryption_detail: string | null
}

export default function ProviderCatalogDetails({
  provider,
}: {
  provider: ProviderCatalogEntry | undefined
}) {
  if (!provider) return null
  return (
    <details className="provider-catalog-details">
      <summary>Supported access and verification</summary>
      <p><strong>Sign-in:</strong> {provider.auth_method}</p>
      <p><strong>Trusted endpoint:</strong> <code>{provider.endpoint}</code> · {provider.protocol}</p>
      <p><strong>Verification:</strong> {provider.verification_behavior}</p>
      <ul>
        {provider.read_capabilities.map((capability) => <li key={capability}>{capability}</li>)}
      </ul>
    </details>
  )
}
