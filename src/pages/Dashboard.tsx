// Dashboard com números REAIS do banco via /backend/v1/dashboard/summary.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { getMySummary } from '@/lib/gestor/api'
import { useSession } from '@/lib/gestor/session'
import { useAnimatedNumber, formatCurrency } from '@/lib/gestor/format'
import type { AdminSummary } from '@/lib/gestor/types'
import { RefreshCw } from 'lucide-react'

interface StatCardProps {
  label: string
  value: number
  prefix?: string
  isCurrency?: boolean
  href: string
}

function StatCard({ label, value, prefix, isCurrency, href }: StatCardProps) {
  const animated = useAnimatedNumber(value)
  const display = isCurrency
    ? formatCurrency(animated)
    : Math.round(animated).toLocaleString('pt-BR')
  return (
    <Link
      to={href}
      className="block focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-lg"
    >
      <Card className="gold-glow hover:border-primary/40 transition-colors motion-safe:animate-fade-in-up">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-medium text-muted-foreground">{label}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-3xl font-bold tabular-nums">
            <span className="text-gold-gradient">
              {prefix}
              {display}
            </span>
          </p>
        </CardContent>
      </Card>
    </Link>
  )
}

const Dashboard = () => {
  const { user } = useSession()
  const [summary, setSummary] = useState<AdminSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      setSummary(await getMySummary())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao carregar resumo')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">
            Olá, <span className="text-gold-gradient">{user?.name || user?.email}</span>
          </h2>
          <p className="text-sm text-muted-foreground">
            Resumo em tempo real da sua empresa · papel:{' '}
            <Badge variant="outline">{user?.role || '—'}</Badge>
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={load}
          disabled={loading}
          aria-label="Atualizar resumo"
        >
          <RefreshCw className={'h-4 w-4 mr-2' + (loading ? ' animate-spin' : '')} />
          Atualizar
        </Button>
      </div>

      {error && (
        <Card className="border-destructive/50">
          <CardContent className="pt-6 text-sm text-destructive">{error}</CardContent>
        </Card>
      )}

      {loading && !summary && (
        <p className="text-sm text-muted-foreground">Carregando números reais do banco…</p>
      )}

      {summary && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Clientes" value={summary.clients} href="/clientes" />
            <StatCard label="Revendedores" value={summary.resellers} href="/revendedores" />
            <StatCard label="Servidores XUI" value={summary.servers} href="/servidores" />
            <StatCard
              label="Créditos em revenda"
              value={summary.creditsInTenant}
              href="/revendedores"
            />
            <StatCard
              label="Receita registrada"
              value={summary.revenue}
              isCurrency
              href="/planos"
            />
            <StatCard label="Planos" value={summary.plans} href="/planos" />
            <StatCard label="Pacotes de crédito" value={summary.packages} href="/planos" />
            <StatCard label="Renovações" value={summary.renewals} href="/clientes" />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Card className="border-destructive/40">
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Clientes vencidos
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-bold text-destructive tabular-nums">
                  {summary.expired}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Vencem em até 7 dias
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-bold text-gold-gradient tabular-nums">
                  {summary.expiringSoon}
                </p>
              </CardContent>
            </Card>
          </div>
          {!user?.role && (
            <Card>
              <CardContent className="pt-6 text-sm text-muted-foreground">
                Sua conta ainda não tem papel no painel. Peça ao administrador da empresa para
                promover seu acesso.
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  )
}

export default Dashboard
