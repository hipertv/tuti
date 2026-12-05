import { useState, useEffect, useMemo, useCallback, type ReactNode } from 'react'
import { getInvoices } from '@/services/billing'
import { getResellers, createAuditLog } from '@/services/data'
import { triggerSigmaSync } from '@/services/sigma'
import type { Invoice, Reseller } from '@/types/iptv'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableCaption,
} from '@/components/ui/table'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useAnimatedNumber } from '@/hooks/use-animated-number'
import { cn } from '@/lib/utils'
import { PageHeader } from '@/components/PageHeader'
import { KpiCard } from '@/components/KpiCard'
import { toast } from 'sonner'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Cell,
  ResponsiveContainer,
} from 'recharts'
import {
  ShoppingCart,
  TrendingUp,
  Clock,
  AlertCircle,
  Receipt,
  RefreshCw,
  Loader2,
  Calendar,
  Network,
} from 'lucide-react'
import {
  previousPeriodRange,
  previousPeriodLabel,
  variationPct,
  VariationPill,
  ComparisonChart,
} from '@/components/sales/PeriodComparison'

type PeriodPreset = 'MONTH' | 'D30' | 'D90' | 'ALL' | 'CUSTOM'

interface ResellerSalesRow {
  reseller: Reseller
  invoiceCount: number
  paidCount: number
  pendingCount: number
  overdueCount: number
  totalBilled: number
  totalPaid: number
  totalPending: number
  totalOverdue: number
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

function startOfCurrentMonth(): string {
  const d = new Date()
  return new Date(d.getFullYear(), d.getMonth(), 1).toISOString().split('T')[0]
}

function todayStr(): string {
  return new Date().toISOString().split('T')[0]
}

function daysAgoStr(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return d.toISOString().split('T')[0]
}

function resolvePeriodRange(
  preset: PeriodPreset,
  from: string,
  to: string,
): { from: string; to: string } {
  switch (preset) {
    case 'MONTH':
      return { from: startOfCurrentMonth(), to: todayStr() }
    case 'D30':
      return { from: daysAgoStr(30), to: todayStr() }
    case 'D90':
      return { from: daysAgoStr(90), to: todayStr() }
    case 'CUSTOM':
      return { from: from || '0000-01-01', to: to || '9999-12-31' }
    default:
      return { from: '0000-01-01', to: '9999-12-31' }
  }
}

// Página Relatório de Vendas — consolidação de faturas por revendedor direto
export default function RelatorioVendas() {
  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [resellers, setResellers] = useState<Reseller[]>([])
  const [loading, setLoading] = useState(true)
  const [syncing, setSyncing] = useState(false)

  // Filtro de período
  const [preset, setPreset] = useState<PeriodPreset>('MONTH')
  const [customFrom, setCustomFrom] = useState(startOfCurrentMonth())
  const [customTo, setCustomTo] = useState(todayStr())

  useEffect(() => {
    document.title = 'Relatório de Vendas por Revendedor | Gestor SaaS IPTV'
    loadData()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const loadData = useCallback(async () => {
    setLoading(true)
    try {
      const [inv, res] = await Promise.all([getInvoices(), getResellers()])
      setInvoices(inv)
      setResellers(res.filter((r) => r.is_direct))
    } catch (err: any) {
      toast.error('Erro ao carregar dados do relatório: ' + (err?.message || 'Falha'))
    } finally {
      setLoading(false)
    }
  }, [])

  const handleSync = useCallback(async () => {
    setSyncing(true)
    try {
      const res = await triggerSigmaSync()
      if (res.success) {
        toast.success('Sincronização concluída! Relatório atualizado.')
        loadData()
      } else {
        toast.error('Erro na sincronização: ' + res.message)
      }
    } catch (err: any) {
      toast.error('Falha ao sincronizar: ' + (err?.message || 'Falha'))
    } finally {
      setSyncing(false)
    }
  }, [loadData])

  const range = useMemo(
    () => resolvePeriodRange(preset, customFrom, customTo),
    [preset, customFrom, customTo],
  )

  const periodInvoices = useMemo(() => {
    return invoices.filter((inv) => {
      if (inv.target_type !== 'reseller') return false
      const created = (inv.created || '').slice(0, 10)
      return created >= range.from && created <= range.to
    })
  }, [invoices, range])

  // Consolidação por revendedor — apenas revendas diretas da conta principal
  const rows = useMemo<ResellerSalesRow[]>(() => {
    return resellers
      .map((reseller) => {
        // A fatura pode referenciar o revendedor por id ou username (dados históricos)
        const rsInvoices = periodInvoices.filter(
          (inv) =>
            (inv.reseller_id && inv.reseller_id === reseller.id) ||
            (!inv.reseller_id && inv.reseller_username === reseller.username),
        )

        const sum = (status: Invoice['status']) =>
          rsInvoices
            .filter((inv) => inv.status === status)
            .reduce((acc, inv) => acc + (inv.amount || 0), 0)

        const count = (status: Invoice['status']) =>
          rsInvoices.filter((inv) => inv.status === status).length

        return {
          reseller,
          invoiceCount: rsInvoices.length,
          paidCount: count('PAID'),
          pendingCount: count('PENDING'),
          overdueCount: count('OVERDUE'),
          totalBilled: rsInvoices
            .filter((inv) => inv.status !== 'CANCELED')
            .reduce((acc, inv) => acc + (inv.amount || 0), 0),
          totalPaid: sum('PAID'),
          totalPending: sum('PENDING'),
          totalOverdue: sum('OVERDUE'),
        }
      })
      .filter((row) => row.invoiceCount > 0)
      .sort((a, b) => b.totalBilled - a.totalBilled)
  }, [resellers, periodInvoices])

  const totals = useMemo(() => {
    return rows.reduce(
      (acc, r) => ({
        billed: acc.billed + r.totalBilled,
        paid: acc.paid + r.totalPaid,
        pending: acc.pending + r.totalPending,
        overdue: acc.overdue + r.totalOverdue,
        invoices: acc.invoices + r.invoiceCount,
      }),
      { billed: 0, paid: 0, pending: 0, overdue: 0, invoices: 0 },
    )
  }, [rows])

  // Período anterior equivalente (mesma duração, deslocado)
  const prevRange = useMemo(
    () => previousPeriodRange(preset, range, customFrom),
    [preset, range, customFrom],
  )

  const prevPeriodInvoices = useMemo(() => {
    return invoices.filter((inv) => {
      if (inv.target_type !== 'reseller') return false
      const created = (inv.created || '').slice(0, 10)
      return created >= prevRange.from && created <= prevRange.to
    })
  }, [invoices, prevRange])

  const prevRows = useMemo<ResellerSalesRow[]>(() => {
    return resellers
      .map((reseller) => {
        const rsInvoices = prevPeriodInvoices.filter(
          (inv) =>
            (inv.reseller_id && inv.reseller_id === reseller.id) ||
            (!inv.reseller_id && inv.reseller_username === reseller.username),
        )

        const sum = (status: Invoice['status']) =>
          rsInvoices
            .filter((inv) => inv.status === status)
            .reduce((acc, inv) => acc + (inv.amount || 0), 0)

        const count = (status: Invoice['status']) =>
          rsInvoices.filter((inv) => inv.status === status).length

        return {
          reseller,
          invoiceCount: rsInvoices.length,
          paidCount: count('PAID'),
          pendingCount: count('PENDING'),
          overdueCount: count('OVERDUE'),
          totalBilled: rsInvoices
            .filter((inv) => inv.status !== 'CANCELED')
            .reduce((acc, inv) => acc + (inv.amount || 0), 0),
          totalPaid: sum('PAID'),
          totalPending: sum('PENDING'),
          totalOverdue: sum('OVERDUE'),
        }
      })
      .filter((row) => row.invoiceCount > 0)
      .sort((a, b) => b.totalBilled - a.totalBilled)
  }, [resellers, prevPeriodInvoices])

  const prevTotals = useMemo(() => {
    return prevRows.reduce(
      (acc, r) => ({
        billed: acc.billed + r.totalBilled,
        paid: acc.paid + r.totalPaid,
        pending: acc.pending + r.totalPending,
        overdue: acc.overdue + r.totalOverdue,
        invoices: acc.invoices + r.invoiceCount,
      }),
      { billed: 0, paid: 0, pending: 0, overdue: 0, invoices: 0 },
    )
  }, [prevRows])

  // Gráfico: receita (faturado) por revendedor, barras horizontais
  const chartData = useMemo(() => {
    return rows.slice(0, 8).map((r) => ({
      name: r.reseller.username,
      Faturado: Number(r.totalBilled.toFixed(2)),
      Recebido: Number(r.totalPaid.toFixed(2)),
    }))
  }, [rows])

  // Dados do gráfico comparativo atual × anterior, por revendedor
  const comparisonData = useMemo(() => {
    const usernames = new Set<string>()
    rows.forEach((r) => usernames.add(r.reseller.username))
    prevRows.forEach((r) => usernames.add(r.reseller.username))
    const byName = new Map(rows.map((r) => [r.reseller.username, r]))
    const prevByName = new Map(prevRows.map((r) => [r.reseller.username, r]))
    return Array.from(usernames)
      .slice(0, 10)
      .map((username) => ({
        name: username,
        Atual: Number((byName.get(username)?.totalBilled ?? 0).toFixed(2)),
        Anterior: Number((prevByName.get(username)?.totalBilled ?? 0).toFixed(2)),
      }))
      .sort((a, b) => b.Atual + b.Anterior - (a.Atual + a.Anterior))
  }, [rows, prevRows])

  const periodLabel = useMemo(() => {
    if (preset === 'ALL') return 'todo o histórico'
    return `${range.from.split('-').reverse().join('/')} a ${range.to.split('-').reverse().join('/')}`
  }, [preset, range])

  const prevLabel = useMemo(() => previousPeriodLabel(preset, prevRange), [preset, prevRange])

  // Registro de auditoria da consulta/geração do relatório (com comparativo)
  useEffect(() => {
    if (loading) return
    const noComparable = preset === 'ALL'
    createAuditLog(
      'REPORT_GENERATED',
      'relatorio-vendas-por-revendedor',
      noComparable
        ? `Período: ${periodLabel} • ${rows.length} revendedor(es) • ${totals.invoices} fatura(s) • Faturado: ${BRL(totals.billed)}`
        : `Período: ${periodLabel} vs ${prevLabel} • ${rows.length} revendedor(es) • ${totals.invoices} fatura(s) • Faturado: ${BRL(totals.billed)} (anterior: ${BRL(prevTotals.billed)})`,
    ).catch(() => {
      /* falha de auditoria não bloqueia a consulta */
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loading, preset, customFrom, customTo])

  if (loading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-9 w-72" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-32 rounded-3xl" />
          ))}
        </div>
        <Skeleton className="h-80 rounded-3xl" />
        <Skeleton className="h-80 rounded-3xl" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Inteligência comercial"
        title="Relatório de Vendas"
        description="Faturamento, recebimentos e inadimplência consolidados por revendedor direto da conta principal — calculados a partir das faturas reais."
        actions={
          <>
            <Button
              onClick={loadData}
              variant="outline"
              size="sm"
              className="gap-2 rounded-xl font-semibold transition-all hover:border-primary/50 hover:text-primary"
            >
              <RefreshCw className={cn('size-4', loading && 'animate-spin')} aria-hidden="true" />
              Atualizar
            </Button>
            <Button
              onClick={handleSync}
              size="sm"
              disabled={syncing}
              className="btn-bold gap-2 rounded-xl"
            >
              {syncing ? (
                <>
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  Sincronizando…
                </>
              ) : (
                'Sincronizar Sigma'
              )}
            </Button>
          </>
        }
      />

      {/* Filtro de período */}
      <Card className="stagger-in">
        <CardContent className="grid grid-cols-1 gap-4 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1">
            <Label htmlFor="period-select" className="text-xs">
              Período de Análise
            </Label>
            <Select value={preset} onValueChange={(v: PeriodPreset) => setPreset(v)}>
              <SelectTrigger id="period-select">
                <SelectValue placeholder="Selecione o período" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="MONTH">Mês atual</SelectItem>
                <SelectItem value="D30">Últimos 30 dias</SelectItem>
                <SelectItem value="D90">Últimos 90 dias</SelectItem>
                <SelectItem value="ALL">Todo o histórico</SelectItem>
                <SelectItem value="CUSTOM">Personalizado</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1">
            <Label htmlFor="period-from" className="text-xs">
              De
            </Label>
            <Input
              id="period-from"
              type="date"
              value={
                preset === 'MONTH'
                  ? range.from
                  : preset === 'D30'
                    ? range.from
                    : preset === 'D90'
                      ? range.from
                      : customFrom
              }
              disabled={preset !== 'CUSTOM'}
              onChange={(e) => setCustomFrom(e.target.value)}
            />
          </div>

          <div className="space-y-1">
            <Label htmlFor="period-to" className="text-xs">
              Até
            </Label>
            <Input
              id="period-to"
              type="date"
              value={preset === 'CUSTOM' ? customTo : range.to}
              disabled={preset !== 'CUSTOM'}
              onChange={(e) => setCustomTo(e.target.value)}
            />
          </div>

          <div className="flex items-end">
            <div className="flex items-center gap-2 rounded-xl bg-muted/50 px-3 py-2 text-xs text-muted-foreground ring-1 ring-inset ring-border/60">
              <Calendar className="size-4 text-orange-400" aria-hidden="true" />
              <span>
                {totals.invoices} fatura(s) de revenda em {periodLabel}
              </span>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Cards de totais com comparação vs período anterior — padrão KpiCard do tema novo */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <SalesKpiCard
          title="Total Faturado"
          value={totals.billed}
          previous={prevTotals.billed}
          preset={preset}
          icon={<ShoppingCart className="size-5" />}
          footer={`${totals.invoices} fatura(s) emitida(s)`}
        />
        <SalesKpiCard
          title="Recebido (Pagas)"
          value={totals.paid}
          previous={prevTotals.paid}
          preset={preset}
          icon={<TrendingUp className="size-5" />}
          footer="Faturas confirmadas como pagas"
          tone="positive"
        />
        <SalesKpiCard
          title="Pendente"
          value={totals.pending}
          previous={prevTotals.pending}
          preset={preset}
          icon={<Clock className="size-5" />}
          footer="Aguardando pagamento Pix"
        />
        <SalesKpiCard
          title="Vencido"
          value={totals.overdue}
          previous={prevTotals.overdue}
          preset={preset}
          icon={<AlertCircle className="size-5" />}
          footer="Faturas em atraso na conta"
          tone="negative"
        />
      </div>

      {/* Gráfico comparativo: período atual × anterior, barras lado a lado */}
      <ComparisonChart data={comparisonData} currentLabel={periodLabel} previousLabel={prevLabel} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Gráfico de receita por revendedor */}
        <Card className="card-hover stagger-in" style={{ animationDelay: '60ms' }}>
          <CardHeader className="border-b px-6 py-4">
            <CardTitle className="text-base font-semibold flex items-center gap-2">
              <TrendingUp className="size-4 text-lime-400" aria-hidden="true" />
              Receita por Revendedor
            </CardTitle>
            <CardDescription className="text-xs">
              Faturado × recebido no período selecionado (top 8 revendas).
            </CardDescription>
          </CardHeader>
          <CardContent className="p-4">
            {chartData.length === 0 ? (
              <EmptyState onSync={handleSync} syncing={syncing} />
            ) : (
              <div className="h-80">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={chartData}
                    layout="vertical"
                    margin={{ top: 4, right: 16, bottom: 0, left: 8 }}
                    barCategoryGap="26%"
                  >
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="hsl(var(--border))"
                      horizontal={false}
                    />
                    <XAxis
                      type="number"
                      tick={{ fill: 'hsl(var(--muted-foreground))', fontSize: 11 }}
                      tickLine={false}
                      axisLine={false}
                      tickFormatter={(v) => BRL(Number(v))}
                    />
                    <YAxis
                      type="category"
                      dataKey="name"
                      tick={{ fill: 'hsl(var(--muted-foreground))', fontSize: 11 }}
                      tickLine={false}
                      axisLine={false}
                      width={120}
                    />
                    <Tooltip
                      contentStyle={tooltipContentStyle}
                      labelStyle={tooltipLabelStyle}
                      cursor={{ fill: 'hsl(var(--muted))', opacity: 0.4 }}
                      formatter={(value, name) => [BRL(Number(value)), String(name)]}
                    />
                    <Bar
                      dataKey="Faturado"
                      radius={[0, 8, 8, 0]}
                      animationDuration={900}
                      animationEasing="ease-out"
                    >
                      {chartData.map((entry, i) => (
                        <Cell
                          key={entry.name}
                          fill={
                            [
                              '#f97316',
                              '#e879f9',
                              '#a3e635',
                              '#8b5cf6',
                              '#fb923c',
                              '#d946ef',
                              '#84cc16',
                              '#a78bfa',
                            ][i % 8]
                          }
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Tabela detalhada por revendedor */}
        <Card className="card-hover stagger-in" style={{ animationDelay: '120ms' }}>
          <CardHeader className="border-b px-6 py-4">
            <CardTitle className="text-base font-semibold flex items-center gap-2">
              <Network className="size-4 text-fuchsia-400" aria-hidden="true" />
              Consolidação por Revendedor
            </CardTitle>
            <CardDescription className="text-xs">
              Quantidade de faturas por situação e valores consolidados (R$).
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table>
                <TableCaption className="py-2 text-xs">
                  Vendas de revendedores diretos no período {periodLabel}.
                </TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">Revendedor</TableHead>
                    <TableHead scope="col" className="text-center">
                      Faturas
                    </TableHead>
                    <TableHead scope="col" className="text-center">
                      Pagas
                    </TableHead>
                    <TableHead scope="col" className="text-center">
                      Pend.
                    </TableHead>
                    <TableHead scope="col" className="text-center">
                      Venc.
                    </TableHead>
                    <TableHead scope="col" className="text-right">
                      Faturado
                    </TableHead>
                    <TableHead scope="col" className="text-right">
                      Recebido
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.length === 0 ? (
                    <TableRow>
                      <TableCell
                        colSpan={7}
                        className="text-center py-10 text-xs text-muted-foreground"
                      >
                        Nenhuma fatura de revendedor no período. Ajuste o filtro ou sincronize os
                        dados do Sigma.
                      </TableCell>
                    </TableRow>
                  ) : (
                    rows.map((r) => (
                      <TableRow key={r.reseller.id} className="transition-colors hover:bg-muted/50">
                        <TableCell>
                          <div className="flex flex-col">
                            <span className="font-mono text-sm font-semibold text-foreground">
                              {r.reseller.username}
                            </span>
                            <span className="text-[11px] text-muted-foreground">
                              {r.reseller.name || 'Sem nome'}
                            </span>
                          </div>
                        </TableCell>
                        <TableCell className="text-center text-xs font-semibold">
                          {r.invoiceCount}
                        </TableCell>
                        <TableCell className="text-center">
                          <Badge variant="default" className="bg-lime-500 text-black">
                            {r.paidCount}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-center">
                          <Badge variant="outline" className="border-amber-500 text-amber-400">
                            {r.pendingCount}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-center">
                          <Badge variant="destructive">{r.overdueCount}</Badge>
                        </TableCell>
                        <TableCell className="text-right text-xs font-bold text-orange-400">
                          {BRL(r.totalBilled)}
                        </TableCell>
                        <TableCell className="text-right text-xs font-bold text-lime-400">
                          {BRL(r.totalPaid)}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Resumo de inadimplência */}
      {rows.length > 0 && (
        <Card className="card-hover stagger-in" style={{ animationDelay: '180ms' }}>
          <CardHeader className="border-b px-6 py-4">
            <CardTitle className="text-base font-semibold flex items-center gap-2">
              <Receipt className="size-4 text-orange-400" aria-hidden="true" />
              Resumo do Período
            </CardTitle>
            <CardDescription className="text-xs">
              Comparativo geral entre faturado, recebido e a receber.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-4 p-4 sm:grid-cols-3">
            <div className="rounded-2xl bg-muted/50 p-4 ring-1 ring-inset ring-border/60">
              <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                Taxa de Conversão
              </p>
              <p className="mt-1 text-2xl font-extrabold tabular-nums text-lime-400">
                {totals.billed > 0 ? `${((totals.paid / totals.billed) * 100).toFixed(1)}%` : '—'}
              </p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                Recebido ÷ faturado no período
              </p>
            </div>
            <div className="rounded-2xl bg-muted/50 p-4 ring-1 ring-inset ring-border/60">
              <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                A Receber
              </p>
              <p className="mt-1 text-2xl font-extrabold tabular-nums text-violet-400">
                {BRL(totals.pending)}
              </p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                {totals.pending > 0 ? 'Cobranças pendentes em aberto' : 'Nada pendente'}
              </p>
            </div>
            <div className="rounded-2xl bg-muted/50 p-4 ring-1 ring-inset ring-border/60">
              <p className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                Em Risco
              </p>
              <p className="mt-1 text-2xl font-extrabold tabular-nums text-rose-400">
                {BRL(totals.overdue)}
              </p>
              <p className="mt-1 text-[11px] text-muted-foreground">
                {totals.overdue > 0 ? 'Vencidos — priorize a cobrança' : 'Nenhuma fatura vencida'}
              </p>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

// KPI com número animado + variação vs período anterior, sobre o KpiCard compartilhado
function SalesKpiCard({
  title,
  value,
  previous,
  preset,
  icon,
  footer,
  tone = 'default',
}: {
  title: string
  value: number
  previous: number
  preset: PeriodPreset
  icon: ReactNode
  footer: string
  tone?: 'default' | 'positive' | 'negative'
}) {
  const animated = useAnimatedNumber(value, 900)
  const pct = variationPct(value, previous)
  const noBaseLabel = preset === 'ALL' ? '—' : 'novo'
  return (
    <KpiCard
      label={title}
      className="stagger-in"
      value={animated.toLocaleString('pt-BR', {
        style: 'currency',
        currency: 'BRL',
        minimumFractionDigits: 2,
      })}
      tone={tone}
      icon={icon}
      hint={
        <span className="flex flex-wrap items-center gap-2">
          <VariationPill pct={pct} noBaseLabel={noBaseLabel} />
          <span>anterior: {BRL(previous)}</span>
        </span>
      }
    />
  )
}

// Estado vazio convidando a sincronizar dados do Sigma
function EmptyState({ onSync, syncing }: { onSync: () => void; syncing: boolean }) {
  return (
    <div
      className="flex h-80 flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-border/70 text-center"
      role="status"
    >
      <Network className="size-10 opacity-40" aria-hidden="true" />
      <p className="text-sm font-semibold text-foreground">Nenhuma venda registrada no período</p>
      <p className="max-w-[280px] text-xs text-muted-foreground">
        Emita faturas para revendedores na tela Cobranças & Pix ou sincronize com a API Sigma para
        importar seus dados.
      </p>
      <Button size="sm" className="btn-bold gap-2 rounded-xl" onClick={onSync} disabled={syncing}>
        {syncing ? (
          <>
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            Sincronizando…
          </>
        ) : (
          <>
            <RefreshCw className="size-4" aria-hidden="true" />
            Sincronizar Sigma
          </>
        )}
      </Button>
    </div>
  )
}
