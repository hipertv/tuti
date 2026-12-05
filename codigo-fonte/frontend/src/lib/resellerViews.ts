import type { Client, Reseller } from '@/types/iptv'
import { expiryOffset } from '@/lib/expiry'

/**
 * Visão de revendedores DERIVADA dos clientes: o endpoint /resellers do Sigma
 * retorna 404 para o token atual (permissão não liberada no plano), mas cada
 * cliente importado traz o campo `reseller_username` preenchido com o login
 * real do revendedor de origem. Agregar os clientes por esse campo revela quem
 * são os revendedores reais, quantos clientes cada um tem e quantos vencidos —
 * sem inventar dados e sem depender do endpoint bloqueado.
 *
 * Regras:
 * - Sem revendedor (string vazia) o cliente NÃO gera linha (é cliente direto).
 * - Um revendedor só entra na lista se tiver clientes OU se existir na coleção
 *   `resellers` (importação que um dia funcionar).
 * - Créditos/mensalidade só existem para quem está na coleção `resellers`;
 *   para os derivados, esses campos ficam indisponíveis (não são inventados).
 */

export interface DerivedResellerRow {
  /** Login do revendedor no Sigma (campo clients.reseller_username). */
  username: string
  /** Registro da coleção `resellers`, quando existir para esse login. */
  reseller: Reseller | null
  /** De onde vem a linha: coleção real, agregação dos clientes ou ambos. */
  source: 'catalog' | 'derived' | 'both'
  /** Nome de exibição (coleção) ou o próprio login (derivado). */
  name: string
  /** Número de clientes vinculados a esse revendedor. */
  totalClients: number
  /** Clientes ativos (status ACTIVE; TRIAL é exibido à parte). */
  activeClients: number
  /** Clientes de teste que ainda não venceram. */
  trialClients: number
  /** Vencidos: expires_at antes de hoje (independente do status). */
  expiredClients: number
  /** Bloqueados ou inativos ainda não vencidos. */
  blockedClients: number
  /** Data do próximo vencimento entre os clientes (ISO ou null). */
  nextExpiry: string | null
}

export function deriveResellerRows(
  clients: Client[],
  catalog: Reseller[],
  now = Date.now(),
): DerivedResellerRow[] {
  // Mapa por login: entradas criadas pela agregação dos clientes
  const map = new Map<string, DerivedResellerRow>()

  for (const res of catalog) {
    map.set(res.username, {
      username: res.username,
      reseller: res,
      source: 'catalog',
      name: res.name || res.username,
      totalClients: 0,
      activeClients: 0,
      trialClients: 0,
      expiredClients: 0,
      blockedClients: 0,
      nextExpiry: null,
    })
  }

  for (const client of clients) {
    const login = (client.reseller_username || '').trim()
    if (!login) continue // cliente direto da conta master — sem revendedor

    let row = map.get(login)
    if (!row) {
      row = {
        username: login,
        reseller: null,
        source: 'derived',
        name: login,
        totalClients: 0,
        activeClients: 0,
        trialClients: 0,
        expiredClients: 0,
        blockedClients: 0,
        nextExpiry: null,
      }
      map.set(login, row)
    } else if (row.source === 'catalog') {
      row.source = 'both'
    }

    row.totalClients += 1

    // Vencido: data de vencimento anterior a hoje (mesma regra do dashboard)
    const expired = client.status === 'EXPIRED' || (expiryOffset(client.expires_at, now) ?? 1) < 0

    if (expired) {
      row.expiredClients += 1
    } else if (client.status === 'ACTIVE') {
      row.activeClients += 1
    } else if (client.status === 'TRIAL') {
      row.trialClients += 1
    } else {
      row.blockedClients += 1
    }

    const t = client.expires_at ? Date.parse(client.expires_at) : NaN
    if (!Number.isNaN(t) && (row.nextExpiry === null || t < Date.parse(row.nextExpiry))) {
      row.nextExpiry = client.expires_at
    }
  }

  return Array.from(map.values()).sort((a, b) => b.totalClients - a.totalClients)
}

export interface ResellerViewTotals {
  resellers: number
  fromCatalog: number
  derivedOnly: number
  totalClients: number
  activeClients: number
  expiredClients: number
}

export function computeResellerTotals(rows: DerivedResellerRow[]): ResellerViewTotals {
  return rows.reduce(
    (acc, r) => ({
      resellers: acc.resellers + 1,
      fromCatalog: acc.fromCatalog + (r.reseller ? 1 : 0),
      derivedOnly: acc.derivedOnly + (r.reseller ? 0 : 1),
      totalClients: acc.totalClients + r.totalClients,
      activeClients: acc.activeClients + r.activeClients,
      expiredClients: acc.expiredClients + r.expiredClients,
    }),
    {
      resellers: 0,
      fromCatalog: 0,
      derivedOnly: 0,
      totalClients: 0,
      activeClients: 0,
      expiredClients: 0,
    },
  )
}
