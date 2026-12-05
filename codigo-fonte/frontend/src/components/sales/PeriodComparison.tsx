import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { ArrowUp, ArrowDown, Minus, GitCompareArrows } from 'lucide-react'

// Comparação entre períodos do Relatório de Vendas por Revendedor

export interface PeriodMetrics {
  billed: number
  paid: number
  pending: number
  overdue: number
  invoices: number
}

export interface DateRange {
  from: string
  to: string
}

const BRL = (v: number) => v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })

const tooltipContentStyle = {
  backgroundColor: 'hsl(var(--popover))',
  border: '1px solid hsl(var(--border))',
  borderRadius: '12px',
  fontSize: '12px',
  boxShadow: '0 8px 24px -8px rgb(0 0 0 / 0.35)',
  color: 'hsl(var(--popover-foreground))',
}

const tooltipLabelStyle = { color: 'hsl(var(--muted-foreground))', fontWeight: 600 }

const fmtDate = (iso: string) => iso.split('-').reverse().join('/')

function shiftDays(iso: string, days: number): string {
  const d = new Date(iso + 'T00:00:00')
  d.setDate(d.getDate() + days)
  return d.toISOString().split('T')[0]
}

/** Duração de um intervalo em dias (limite inclusivo) */
function durationDays(range: DateRange): number {
  const from = new Date(range.from + 'T00:00:00')
  const to = new Date(range.to + 'T00:00:00')
  return Math.max(1, Math.round((to.getTime() - from.getTime()) / 86400000) + 1)
}

/**
 * Período anterior equivalente: mesma duração, imediatamente antes.
 * - Mês atual → mês anterior completo (calendário)
 * - Personalizado com "de" preenchido → janela de igual duração terminando na véspera de "de"
 * - Todo o histórico → não há anterior comparável (janela vazia)
 * - Demais (30/90 dias) → mesma duração deslocada para trás
 */
export function previousPeriodRange(
  preset: string,
  current: DateRange,
  customFrom: string,
): DateRange {
  if (preset === 'MONTH') {
    const now = new Date()
    const first = new Date(now.getFullYear(), now.getMonth() - 1, 1)
    const last = new Date(now.getFullYear(), now.getMonth(), 0)
    return { from: first.toISOString().split('T')[0], to: last.toISOString().split('T')[0] }
  }
  if (preset === 'ALL') return { from: '0000-01-02', to: '0000-01-01' }
  const days = durationDays(current)
  if (preset === 'CUSTOM' && customFrom) {
    return { from: shiftDays(customFrom, -days), to: shiftDays(customFrom, -1) }
  }
  return { from: shiftDays(current.from, -days), to: shiftDays(current.from, -1) }
}

/** Rótulo legível do período anterior equivalente */
export function previousPeriodLabel(preset: string, prev: DateRange): string {
  if (preset === 'ALL') return '— (sem anterior comparável)'
  return `${fmtDate(prev.from)} a ${fmtDate(prev.to)}`
}

/** Variação percentual em relação à base anterior.
 *  null = sem base comparável (anterior zerado ou valores idempotentes vazios). */
export function variationPct(current: number, previous: number): number | null {
  if (previous === 0) return null
  const pct = ((current - previous) / previous) * 100
  return Number.isFinite(pct) ? pct : null
}

const fmtPct = (pct: number) => `${pct > 0 ? '+' : ''}${pct.toFixed(1).replace('.', ',')}%`

/** Pílula de variação: seta de alta (lima) ou baixa (rosa), "—" ou "novo".
 *  `onGradient` adapta as cores para dentro dos cards com gradiente claro.
 *  `noBaseLabel` define o texto quando não há base anterior comparável. */
export function VariationPill({
  pct,
  onGradient = false,
  noBaseLabel = 'novo',
}: {
  pct: number | null
  onGradient?: boolean
  noBaseLabel?: string
}) {
  const base = onGradient
    ? 'bg-white/20 text-white ring-1 ring-inset ring-white/30'
    : 'bg-muted/70 text-muted-foreground ring-1 ring-inset ring-border/60'
  if (pct === null) {
    return (
      <span
        className={cn(
          'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold',
          base,
        )}
      >
        <Minus className="size-3" aria-hidden="true" />
        {noBaseLabel}
        <span className="sr-only">sem base anterior comparável</span>
      </span>
    )
  }
  if (pct === 0) {
    return (
      <span
        className={cn(
          'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold tabular-nums',
          base,
        )}
      >
        <Minus className="size-3" aria-hidden="true" />
        0,0%
      </span>
    )
  }
  const up = pct > 0
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold tabular-nums ring-1 ring-inset',
        up
          ? 'bg-lime-500/20 text-lime-300 ring-lime-400/40'
          : 'bg-rose-500/20 text-rose-300 ring-rose-400/40',
      )}
    >
      {up ? (
        <ArrowUp className="size-3" aria-hidden="true" />
      ) : (
        <ArrowDown className="size-3" aria-hidden="true" />
      )}
      {fmtPct(pct)}
    </span>
  )
}

interface ComparisonPoint {
  name: string
  Atual: number
  Anterior: number
}

// Gráfico de barras agrupadas: período atual × anterior, por revendedor
export function ComparisonChart({
  data,
  currentLabel,
  previousLabel,
}: {
  data: ComparisonPoint[]
  currentLabel: string
  previousLabel: string
}) {
  const hasData = data.some((d) => d.Atual > 0 || d.Anterior > 0)

  return (
    <Card className="card-hover stagger-in" style={{ animationDelay: '240ms' }}>
      <CardHeader className="border-b px-6 py-4">
        <CardTitle className="flex items-center gap-2 text-base font-semibold">
          <GitCompareArrows className="size-4 text-orange-400" aria-hidden="true" />
          Comparativo com o Período Anterior
        </CardTitle>
        <CardDescription className="text-xs">
          Faturamento por revendedor —{' '}
          <Badge className="mx-0.5 bg-orange-500 text-black">atual</Badge> {currentLabel} versus{' '}
          <Badge className="mx-0.5 bg-fuchsia-500 text-white">anterior</Badge> {previousLabel}
        </CardDescription>
      </CardHeader>
      <CardContent className="p-4">
        {!hasData ? (
          <div
            className="flex h-72 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border/70 text-center"
            role="status"
          >
            <GitCompareArrows className="size-10 opacity-40" aria-hidden="true" />
            <p className="text-sm font-semibold text-foreground">Sem vendas nos dois períodos</p>
            <p className="max-w-[320px] text-xs text-muted-foreground">
              Emita faturas para revendedores na tela Cobranças &amp; Pix ou sincronize com a API
              Sigma — a comparação aparece aqui automaticamente.
            </p>
          </div>
        ) : (
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 4, right: 16, bottom: 0, left: 8 }} barGap={6}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
                <XAxis
                  dataKey="name"
                  tick={{ fill: 'hsl(var(--muted-foreground))', fontSize: 11 }}
                  tickLine={false}
                  axisLine={false}
                />
                <YAxis
                  tick={{ fill: 'hsl(var(--muted-foreground))', fontSize: 11 }}
                  tickLine={false}
                  axisLine={false}
                  width={96}
                  tickFormatter={(v) => BRL(Number(v))}
                />
                <Tooltip
                  contentStyle={tooltipContentStyle}
                  labelStyle={tooltipLabelStyle}
                  cursor={{ fill: 'hsl(var(--muted))', opacity: 0.4 }}
                  formatter={(value, name) => [BRL(Number(value)), String(name)]}
                />
                <Legend
                  wrapperStyle={{ color: 'hsl(var(--muted-foreground))', fontSize: 11 }}
                  iconType="circle"
                  iconSize={9}
                />
                <Bar
                  dataKey="Atual"
                  name="Período atual"
                  fill="#f97316"
                  radius={[8, 8, 0, 0]}
                  animationDuration={900}
                  animationEasing="ease-out"
                />
                <Bar
                  dataKey="Anterior"
                  name="Período anterior"
                  fill="#e879f9"
                  radius={[8, 8, 0, 0]}
                  animationDuration={900}
                  animationEasing="ease-out"
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
