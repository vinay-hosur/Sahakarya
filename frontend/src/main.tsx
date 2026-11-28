import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import {
  DescopeApplicationProvider,
  DescopeRuntime,
  descopeProjectId,
} from './DescopeRuntime'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {descopeProjectId ? (
      <DescopeApplicationProvider>
        <DescopeRuntime>
          {(runtime) => <App descopeEnabled {...runtime} />}
        </DescopeRuntime>
      </DescopeApplicationProvider>
    ) : (
      <App />
    )}
  </StrictMode>,
)
