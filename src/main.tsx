import { createRoot } from 'react-dom/client'
import App from './App.tsx'
import './main.css'
import ErrorBoundary from './components/ErrorBoundary.tsx'

// @skip-protected: Do not remove. Required for React rendering.
createRoot(document.getElementById('root')!).render(
  <ErrorBoundary key="app-shell">
    <App />
  </ErrorBoundary>,
)
