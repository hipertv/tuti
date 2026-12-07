// ErrorBoundary do Gestor XUI: captura qualquer crash de render (React não
// recupera sozinho) e mostra fallback na identidade visual do painel
// (fundo grafite, texto dourado, botão "Tentar novamente"). Sem dados fictícios.
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'

interface ErrorBoundaryProps {
  children: ReactNode
}

interface ErrorBoundaryState {
  hasError: boolean
  /** Contador de resets: incrementar força remontagem da árvore filha. */
  resetKey: number
}

class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false, resetKey: 0 }

  static getDerivedStateFromError(): Partial<ErrorBoundaryState> {
    return { hasError: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Log no console do navegador: diagnóstico real, sem expor nada na UI.
    console.error('[Gestor XUI] Erro de render capturado:', error, info.componentStack)
  }

  private handleRetry = () => {
    this.setState((prev) => ({ hasError: false, resetKey: prev.resetKey + 1 }))
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="min-h-dvh flex flex-col items-center justify-center bg-background px-4 text-center"
        >
          <div className="w-full max-w-md gold-glow rounded-lg border border-border bg-card p-8 motion-safe:animate-fade-in-up">
            <h1 className="text-2xl font-bold tracking-tight">
              <span className="text-gold-gradient">GESTOR XUI</span>
            </h1>
            <p className="mt-3 text-sm text-muted-foreground">
              Algo deu errado ao carregar o painel. Não foi possível renderizar esta tela.
            </p>
            <p className="mt-2 text-xs text-muted-foreground">
              Suas informações estão seguras — tente novamente ou volte ao login.
            </p>
            <div className="mt-6 flex flex-col gap-2">
              <Button onClick={this.handleRetry} className="w-full" aria-label="Tentar novamente">
                Tentar novamente
              </Button>
              <Button
                variant="outline"
                className="w-full"
                onClick={() => {
                  window.location.href = '/login'
                }}
                aria-label="Ir para o login"
              >
                Ir para o login
              </Button>
            </div>
          </div>
        </div>
      )
    }
    // key força remontagem da subárvore ao clicar em "Tentar novamente".
    return (
      <div key={this.state.resetKey} className="contents">
        {this.props.children}
      </div>
    )
  }
}

export default ErrorBoundary
