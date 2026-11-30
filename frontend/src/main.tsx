import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import {
  DescopeApplicationProvider,
  DescopeRuntime,
} from './DescopeRuntime'
import { descopeAuthEnabled, descopeProjectId } from './descopeConfig'
import './design-refresh.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {descopeProjectId ? (
      <DescopeApplicationProvider>
        <DescopeRuntime>
          {(runtime) => <App descopeEnabled={descopeAuthEnabled} {...runtime} />}
        </DescopeRuntime>
      </DescopeApplicationProvider>
    ) : (
      <App />
    )}
  </StrictMode>,
)
