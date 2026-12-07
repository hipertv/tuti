/* Main App Component - Handles routing (using react-router-dom), query client and other providers - use this file to add all routes */
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { Toaster } from '@/components/ui/toaster'
import { Toaster as Sonner } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import Index from './pages/Index'
import NotFound from './pages/NotFound'
import Layout from './components/Layout'
import { SessionProvider, useSession } from '@/lib/gestor/session'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import ErrorBoundary from './components/ErrorBoundary'
import Clients from './pages/Clients'
import Resellers from './pages/Resellers'
import Servers from './pages/Servers'
import Plans from './pages/Plans'
import Finance from './pages/Finance'
import Integrations from './pages/Integrations'
import Audit from './pages/Audit'
import Settings from './pages/Settings'
import SuperAdmin from './pages/SuperAdmin'

// ONLY IMPORT AND RENDER WORKING PAGES, NEVER ADD PLACEHOLDER COMPONENTS OR PAGES IN THIS FILE
// AVOID REMOVING ANY CONTEXT PROVIDERS FROM THIS FILE (e.g. TooltipProvider, Toaster, Sonner)

function PrivateRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useSession()
  if (loading) {
    return (
      <div className="min-h-dvh flex items-center justify-center text-sm text-muted-foreground">
        Carregando painel…
      </div>
    )
  }
  if (!user) return <Navigate to="/login" replace />
  return <>{children}</>
}

function PublicOnlyRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useSession()
  if (loading) {
    return (
      <div className="min-h-dvh flex items-center justify-center text-sm text-muted-foreground">
        Carregando…
      </div>
    )
  }
  if (user) return <Navigate to="/" replace />
  return <>{children}</>
}

const App = () => (
  <BrowserRouter>
    {/* Externo: captura crash até do SessionProvider/Login. Interno: captura
        crash do painel (Layout/Dashboard) sem derrubar a tela de login. */}
    <ErrorBoundary key="app-root">
      <SessionProvider>
        <TooltipProvider>
          <Toaster />
          <Sonner />
          <ErrorBoundary key="app-routes">
            <Routes>
              <Route
                path="/login"
                element={
                  <PublicOnlyRoute>
                    <Login />
                  </PublicOnlyRoute>
                }
              />
              <Route element={<Layout />}>
                <Route
                  path="/"
                  element={
                    <PrivateRoute>
                      <Dashboard />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/clientes"
                  element={
                    <PrivateRoute>
                      <Clients />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/revendedores"
                  element={
                    <PrivateRoute>
                      <Resellers />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/servidores"
                  element={
                    <PrivateRoute>
                      <Servers />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/planos"
                  element={
                    <PrivateRoute>
                      <Plans />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/financeiro"
                  element={
                    <PrivateRoute>
                      <Finance />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/integracoes"
                  element={
                    <PrivateRoute>
                      <Integrations />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/auditoria"
                  element={
                    <PrivateRoute>
                      <Audit />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/configuracoes"
                  element={
                    <PrivateRoute>
                      <Settings />
                    </PrivateRoute>
                  }
                />
                <Route
                  path="/superadmin"
                  element={
                    <PrivateRoute>
                      <SuperAdmin />
                    </PrivateRoute>
                  }
                />
                <Route path="/painel" element={<Index />} />
                {/* ADD ALL CUSTOM ROUTES MUST BE ADDED HERE */}
              </Route>
              <Route path="*" element={<NotFound />} />
            </Routes>
          </ErrorBoundary>
        </TooltipProvider>
      </SessionProvider>
    </ErrorBoundary>
  </BrowserRouter>
)

export default App
