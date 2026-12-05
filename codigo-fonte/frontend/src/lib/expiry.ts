// Utilitários de data para vencimentos (dias relativos ao início do dia local)
export const DAY_MS = 86_400_000

export function startOfDay(ts: number): number {
  const d = new Date(ts)
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

export function parseTs(value?: string | null): number | null {
  if (!value) return null
  const t = Date.parse(value)
  return Number.isNaN(t) ? null : t
}

// Quantos dias faltam até o vencimento (0 = hoje, negativo = já venceu, null = sem data)
export function expiryOffset(iso?: string | null, now = Date.now()): number | null {
  const t = parseTs(iso)
  if (t === null) return null
  return Math.round((startOfDay(t) - startOfDay(now)) / DAY_MS)
}
