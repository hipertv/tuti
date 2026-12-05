import type { Client, Invoice, Payment } from '@/types/iptv'
import { DAY_MS, expiryOffset, parseTs, startOfDay } from '@/lib/expiry'

// Filtros rápidos vindos dos tiles do dashboard (via ?filtro= na página de Clientes)
export type QuickFilter = 'conexoes' | 'vence-hoje' | 'vence-5d'

export const QUICK_FILTER_LABELS: Record<QuickFilter, string> = {
  conexoes: 'Com conexões agora',
  'vence-hoje': 'Vencem hoje',
  'vence-5d': 'Vencem em até 5 dias',
}

export function isQuickFilter(value: string | null): value is QuickFilter {
  return value === 'conexoes' || value === 'vence-hoje' || value === 'vence-5d'
}

export function matchesQuickFilter(client: Client, filter: QuickFilter, now = Date.now()): boolean {
  if (filter === 'conexoes') return (client.connections || 0) > 0
  const offset = expiryOffset(client.expires_at, now)
  if (offset === null) return false
  if (filter === 'vence-hoje') return offset === 0
  return offset >= 0 && offset <= 5
}

// Variação percentual; null quando a base do período anterior é zero (sem comparação)
export function variationPct(current: number, previous: number): number | null {
  if (previous === 0) return current === 0 ? 0 : null
  return ((current - previous) / previous) * 100
}

// Intervalo [início, fim) de um mês relativo ao atual (0 = este mês, -1 = anterior)
function monthBounds(offset: number, now: Date): [number, number] {
  const start = new Date(now.getFullYear(), now.getMonth() + offset, 1).getTime()
  const end = new Date(now.getFullYear(), now.getMonth() + offset + 1, 1).getTime()
  return [start, end]
}

function inRange(iso: string | undefined | null, [start, end]: [number, number]): boolean {
  const t = parseTs(iso)
  return t !== null && t >= start && t < end
}

export interface CalendarDay {
  offset: number
  label: string
  clients: Client[]
}

export interface DashboardMetrics {
  revenueNow: number
  revenuePrev: number
  revenueVar: number | null
  newClientsNow: number
  newClientsPrev: number
  newClientsVar: number | null
  activeClients: number
  connectionsTotal: number
  clientsOnline: number
  dueToday: number
  dueIn5Days: number
  calendar: CalendarDay[]
  openInvoicesCount: number
  openInvoicesTotal: number
  overdueCount: number
  forecastMonth: number
  dailyRevenue: number[]
}

function dayLabel(offset: number, now: Date): string {
  if (offset === 0) return 'Hoje'
  if (offset === 1) return 'Amanhã'
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset)
  return d.toLocaleDateString('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit' })
}

// Métricas derivadas das coleções reais — nenhum dado fictício
export function computeDashboardMetrics(
  clients: Client[],
  invoices: Invoice[],
  payments: Payment[],
  now = new Date(),
): DashboardMetrics {
  const thisMonth = monthBounds(0, now)
  const prevMonth = monthBounds(-1, now)
  const ts = now.getTime()

  const revenueNow = payments
    .filter((p) => inRange(p.confirmed_at, thisMonth))
    .reduce((acc, p) => acc + (p.amount || 0), 0)
  const revenuePrev = payments
    .filter((p) => inRange(p.confirmed_at, prevMonth))
    .reduce((acc, p) => acc + (p.amount || 0), 0)

  const newClientsNow = clients.filter((c) => inRange(c.created, thisMonth)).length
  const newClientsPrev = clients.filter((c) => inRange(c.created, prevMonth)).length

  const live = clients.filter((c) => c.status === 'ACTIVE' || c.status === 'TRIAL')

  const calendar: CalendarDay[] = []
  for (let offset = 0; offset <= 6; offset++) {
    const dayClients = live.filter((c) => expiryOffset(c.expires_at, ts) === offset)
    calendar.push({ offset, label: dayLabel(offset, now), clients: dayClients })
  }

  const openInvoices = invoices.filter((i) => i.status === 'PENDING' || i.status === 'OVERDUE')
  const openInvoicesTotal = openInvoices.reduce((acc, i) => acc + (i.amount || 0), 0)
  const openThisMonth = openInvoices
    .filter((i) => inRange(i.due_date, thisMonth))
    .reduce((acc, i) => acc + (i.amount || 0), 0)

  // Receita diária dos últimos 14 dias (alimenta o sparkline)
  const dailyRevenue: number[] = []
  for (let i = 13; i >= 0; i--) {
    const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i).getTime()
    const end = start + DAY_MS + 3_600_000 // tolerância para mudança de horário
    dailyRevenue.push(
      payments
        .filter((p) => {
          const t = parseTs(p.confirmed_at)
          return t !== null && t >= start && t < end && startOfDay(t) === startOfDay(start)
        })
        .reduce((acc, p) => acc + (p.amount || 0), 0),
    )
  }

  return {
    revenueNow,
    revenuePrev,
    revenueVar: variationPct(revenueNow, revenuePrev),
    newClientsNow,
    newClientsPrev,
    newClientsVar: variationPct(newClientsNow, newClientsPrev),
    activeClients: live.filter((c) => c.status === 'ACTIVE').length,
    connectionsTotal: clients.reduce((acc, c) => acc + (c.connections || 0), 0),
    clientsOnline: clients.filter((c) => (c.connections || 0) > 0).length,
    dueToday: clients.filter((c) => matchesQuickFilter(c, 'vence-hoje', ts)).length,
    dueIn5Days: clients.filter((c) => matchesQuickFilter(c, 'vence-5d', ts)).length,
    calendar,
    openInvoicesCount: openInvoices.length,
    openInvoicesTotal,
    overdueCount: invoices.filter((i) => i.status === 'OVERDUE').length,
    forecastMonth: revenueNow + openThisMonth,
    dailyRevenue,
  }
}
