export type MonthlyType =
  | 'connection'
  | 'fixed'
  | 'plan'

export type ReloadMode =
  | 'add'
  | 'difference'

export interface MonthlyPlan {
  id: string
  ownerId: string
  name: string
  status: 'active' | 'inactive'
  type: 'connection' | 'fixed'
  valueCents: number
  minConnections: number
  maxConnections: number
}

export interface MonthlySettings {
  enabled: boolean
  type: MonthlyType
  valueCents: number
  extraCents: number
  planId: string | null
  dueDate: string
  dueTime: string
  recurrenceDays: number
  reloadCredits: number
  reloadMode: ReloadMode
  minConnectionsCharge: number
  maxClients: number
}

export interface VerifiedUsage {
  complete: boolean
  connections: number
  activeClients: number
}

function integer(
  value: number,
  name: string,
  max = Number.MAX_SAFE_INTEGER
): number {
  if (
    !Number.isSafeInteger(value) ||
    value < 0 ||
    value > max
  ) {
    throw new Error(`INVALID_${name}`)
  }

  return value
}

export function normalizeResellerUsername(
  username: string
): string {
  const value = username.trim().normalize('NFC')

  if (!/^[\p{L}\p{N}._-]{6,64}$/u.test(value)) {
    throw new Error('INVALID_USERNAME')
  }

  return value
}

export function resellerUsernameKey(
  username: string
): string {
  return normalizeResellerUsername(username)
    .toLowerCase()
}

export function validateResellerPassword(
  password: string,
  requireSymbol = true
): void {
  if (Array.from(password).length < 8) {
    throw new Error('PASSWORD_TOO_SHORT')
  }

  if (requireSymbol && !/[^\p{L}\p{N}]/u.test(password)) {
    throw new Error('PASSWORD_SYMBOL_REQUIRED')
  }

  if (/[\u0000-\u001f\u007f]/u.test(password)) {
    throw new Error('INVALID_PASSWORD')
  }
}

function parseDate(value: string): Date {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    throw new Error('INVALID_DATE')
  }

  const date = new Date(`${value}T12:00:00Z`)

  if (
    !Number.isFinite(date.getTime()) ||
    date.toISOString().slice(0, 10) !== value
  ) {
    throw new Error('INVALID_DATE')
  }

  return date
}

export function validateMonthlySettings(
  settings: MonthlySettings
): void {
  if (typeof settings.enabled !== 'boolean') {
    throw new Error('INVALID_MONTHLY_STATUS')
  }

  if (!['connection', 'fixed', 'plan'].includes(settings.type)) {
    throw new Error('INVALID_MONTHLY_TYPE')
  }

  if (!['add', 'difference'].includes(settings.reloadMode)) {
    throw new Error('INVALID_RELOAD_MODE')
  }

  integer(settings.valueCents, 'MONTHLY_VALUE')
  integer(settings.extraCents, 'MONTHLY_EXTRA')
  integer(settings.reloadCredits, 'RELOAD_CREDITS')
  integer(settings.minConnectionsCharge, 'MIN_CONNECTIONS')
  integer(settings.maxClients, 'MAX_CLIENTS')

  integer(settings.recurrenceDays, 'RECURRENCE', 3650)

  if (settings.recurrenceDays < 1) {
    throw new Error('INVALID_RECURRENCE')
  }

  if (settings.enabled) {
    parseDate(settings.dueDate)

    if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(settings.dueTime)) {
      throw new Error('INVALID_DUE_TIME')
    }

    if (settings.type === 'plan' && !settings.planId) {
      throw new Error('MONTHLY_PLAN_REQUIRED')
    }
  }
}

export function calculateMonthlyBilling(
  settings: MonthlySettings,
  usage: VerifiedUsage,
  ownerId: string,
  plan?: MonthlyPlan
) {
  validateMonthlySettings(settings)

  if (!settings.enabled) {
    throw new Error('MONTHLY_DISABLED')
  }

  if (usage.complete !== true) {
    throw new Error('USAGE_NOT_VERIFIED')
  }

  const connections = integer(
    usage.connections,
    'CONNECTIONS'
  )

  const activeClients = integer(
    usage.activeClients,
    'ACTIVE_CLIENTS'
  )

  let quantity = 1
  let unitCents = settings.valueCents
  let description = 'Valor Fixo'

  if (settings.type === 'connection') {
    quantity = Math.max(
      settings.minConnectionsCharge,
      connections
    )

    description = 'Valor por Conexão'
  }

  if (settings.type === 'plan') {
    if (
      !plan ||
      plan.id !== settings.planId ||
      plan.ownerId !== ownerId ||
      plan.status !== 'active'
    ) {
      throw new Error('MONTHLY_PLAN_NOT_VERIFIED')
    }

    if (!['fixed', 'connection'].includes(plan.type)) {
      throw new Error('INVALID_PLAN_TYPE')
    }

    unitCents = integer(plan.valueCents, 'PLAN_VALUE')

    const minimum = integer(
      plan.minConnections,
      'PLAN_MINIMUM'
    )

    const maximum = integer(
      plan.maxConnections,
      'PLAN_MAXIMUM'
    )

    if (maximum > 0 && maximum < minimum) {
      throw new Error('INVALID_PLAN_LIMITS')
    }

    description = plan.name

    if (plan.type === 'connection') {
      quantity = Math.max(minimum, connections)

      if (maximum > 0) {
        quantity = Math.min(quantity, maximum)
      }
    }
  }

  const totalCents = integer(
    unitCents * quantity + settings.extraCents,
    'TOTAL'
  )

  return {
    type: settings.type,
    description,
    connections,
    activeClients,
    quantity,
    unitCents,
    extraCents: settings.extraCents,
    totalCents,
  }
}

export function calculateCreditReload(
  balanceHundredths: number,
  reloadCredits: number,
  mode: ReloadMode
) {
  integer(balanceHundredths, 'CREDIT_BALANCE')

  const reload = integer(
    integer(reloadCredits, 'RELOAD_CREDITS') * 100,
    'RELOAD_HUNDREDTHS'
  )

  if (mode !== 'add' && mode !== 'difference') {
    throw new Error('INVALID_RELOAD_MODE')
  }

  const target = mode === 'add'
    ? balanceHundredths + reload
    : Math.max(balanceHundredths, reload)

  integer(target, 'CREDIT_TARGET')

  return {
    previousHundredths: balanceHundredths,
    newHundredths: target,
    addedHundredths: target - balanceHundredths,
  }
}

export function nextMonthlyDueDate(
  previousDue: string,
  recurrenceDays: number,
  today: string
): string {
  integer(recurrenceDays, 'RECURRENCE', 3650)

  if (recurrenceDays < 1) {
    throw new Error('INVALID_RECURRENCE')
  }

  const currentDate = parseDate(today)
  const previousDate = parseDate(previousDue)

  const base = new Date(
    Math.max(currentDate.getTime(), previousDate.getTime())
  )

  base.setUTCDate(
    base.getUTCDate() + recurrenceDays
  )

  return base.toISOString().slice(0, 10)
}

export interface ResellerTreeNode {
  id: string
  tenantId: string
  parentId: string | null
  status: 'active' | 'blocked'
}

export function buildResellerTree(
  tenantId: string,
  rootId: string,
  records: ResellerTreeNode[]
) {
  const nodes = new Map<string, ResellerTreeNode>()
  const children = new Map<string, string[]>()

  for (const row of records) {
    if (row.tenantId !== tenantId) {
      throw new Error('CROSS_TENANT_RECORD')
    }

    if (!row.id || nodes.has(row.id)) {
      throw new Error('DUPLICATE_RESELLER')
    }

    if (!['active', 'blocked'].includes(row.status)) {
      throw new Error('INVALID_RESELLER_STATUS')
    }

    nodes.set(row.id, row)

    if (row.parentId !== null) {
      const list = children.get(row.parentId) || []
      list.push(row.id)
      children.set(row.parentId, list)
    }
  }

  if (!nodes.has(rootId)) {
    throw new Error('ROOT_NOT_FOUND')
  }

  for (const row of nodes.values()) {
    if (row.parentId !== null && !nodes.has(row.parentId)) {
      throw new Error('PARENT_NOT_FOUND')
    }
  }

  function isBlocked(id: string): boolean {
    const seen = new Set<string>()
    let current: string | null = id
    let blocked = false

    while (current !== null) {
      if (seen.has(current)) {
        throw new Error('HIERARCHY_CYCLE')
      }

      seen.add(current)

      const row = nodes.get(current)

      if (!row) {
        throw new Error('PARENT_NOT_FOUND')
      }

      blocked ||= row.status === 'blocked'
      current = row.parentId
    }

    return blocked
  }

  for (const id of nodes.keys()) {
    isBlocked(id)
  }

  const result: Array<{
    id: string
    depth: number
    effectivelyBlocked: boolean
  }> = []

  const queue = [{ id: rootId, depth: 0 }]
  const visited = new Set<string>()

  for (let index = 0; index < queue.length; index++) {
    const entry = queue[index]

    if (visited.has(entry.id)) {
      throw new Error('HIERARCHY_CYCLE')
    }

    visited.add(entry.id)

    result.push({
      ...entry,
      effectivelyBlocked: isBlocked(entry.id),
    })

    for (const child of children.get(entry.id) || []) {
      queue.push({
        id: child,
        depth: entry.depth + 1,
      })
    }
  }

  return result
}
