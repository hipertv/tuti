import pb from '@/lib/pocketbase/client'

/**
 * Camada de acesso à API Sigma via proxy backend (/backend/v1/sigma/proxy).
 * O token Bearer fica só no servidor; o frontend envia a operação (op),
 * parâmetros de query, pathParams e corpo. Erros reais (HTTP + mensagem
 * da Sigma) são preservados e propagados para a página exibir.
 */

export interface SigmaProxyResult<T = unknown> {
  data: T
  statusCode: number
}

export class SigmaProxyError extends Error {
  statusCode: number
  data: unknown
  constructor(message: string, statusCode: number, data: unknown) {
    super(message)
    this.name = 'SigmaProxyError'
    this.statusCode = statusCode
    this.data = data
  }
}

export async function sigmaProxy<T = any>(
  op: string,
  opts: {
    params?: Record<string, unknown>
    pathParams?: Record<string, unknown>
    body?: unknown
  } = {},
): Promise<SigmaProxyResult<T>> {
  try {
    const res = await pb.send<SigmaProxyResult<T>>('/backend/v1/sigma/proxy', {
      method: 'POST',
      body: { op, params: opts.params, pathParams: opts.pathParams, body: opts.body },
    })
    return res
  } catch (err: any) {
    // pocketbase js-sdk lança ClientResponseError com status + response.message
    const statusCode: number = err?.status ?? err?.data?.statusCode ?? 0
    const message: string =
      err?.response?.message || err?.data?.message || err?.message || 'Falha ao chamar a API Sigma'
    throw new SigmaProxyError(message, statusCode, err?.data ?? err?.response ?? null)
  }
}

/** Extrai a lista de registros do corpo da Sigma (formatos: [], {data:[]}, {rows:[]} …) */
export function extractList<T = any>(data: any): T[] {
  if (Array.isArray(data)) return data as T[]
  if (Array.isArray(data?.data)) return data.data as T[]
  if (Array.isArray(data?.rows)) return data.rows as T[]
  if (Array.isArray(data?.content)) return data.content as T[]
  if (Array.isArray(data?.items)) return data.items as T[]
  if (Array.isArray(data?.results)) return data.results as T[]
  return []
}

export function extractMessage(data: any): string | undefined {
  return data?.message || data?.error || data?.detail || undefined
}

// ---------------------------------------------------------------------------
// Tipos das entidades Sigma usadas pelas páginas
// ---------------------------------------------------------------------------

export interface SigmaCreditTransaction {
  id: number | string
  action: string
  credits: number
  type: string
  source_user?: string
  source?: { id?: number | string; username?: string }
  destination_user?: string
  destination?: { id?: number | string; username?: string }
  customer?: string
  note?: string
  private_note?: string
  reference?: string
  created_at?: string
  transaction_at?: string
  [key: string]: any
}

export interface SigmaContentRequest {
  id: number | string
  status: string
  title?: string
  description?: string
  customer?: string
  user?: { username?: string }
  username?: string
  created_at?: string
  updated_at?: string
  [key: string]: any
}

export interface SigmaDns {
  id: number | string
  dns: string
  status?: string
  user_id?: number | string
  username?: string
  created_at?: string
  [key: string]: any
}

export interface SigmaBannedContact {
  id: number | string
  value: string
  type: string
  status?: string
  reason?: string
  customer?: string
  username?: string
  created_at?: string
  [key: string]: any
}

export interface SigmaPackageLite {
  id: number | string
  name: string
  credits: number
  connections?: number
  duration_days?: number
  [key: string]: any
}

export interface SigmaUserLite {
  id: number | string
  username: string
  name?: string
  credits?: number
  status?: string
  [key: string]: any
}

// ---------------------------------------------------------------------------
// Operações
// ---------------------------------------------------------------------------

export function listCreditTransactions(params?: Record<string, unknown>) {
  return sigmaProxy<SigmaCreditTransaction[]>('GET /credit-transactions', { params })
}

export function listSigmaPackages() {
  return sigmaProxy<SigmaPackageLite[]>('GET /packages')
}

export function listSigmaUsers(params?: Record<string, unknown>) {
  return sigmaProxy<SigmaUserLite[]>('GET /users', { params })
}

export function addCreditsToUser(userId: number | string, body: Record<string, unknown>) {
  return sigmaProxy('POST /users/credits/add', {
    pathParams: { userId },
    body,
  })
}

export function listContentRequests(params?: Record<string, unknown>) {
  return sigmaProxy<SigmaContentRequest[]>('GET /content-requests', { params })
}

export function setContentRequestStatus(id: number | string, body: Record<string, unknown>) {
  return sigmaProxy('PUT /content-requests/status', {
    pathParams: { id },
    body,
  })
}

export function listRevendaDns(params?: Record<string, unknown>) {
  return sigmaProxy<SigmaDns[]>('GET /users/dns', { params })
}

export function setRevendaDns(body: Record<string, unknown>) {
  return sigmaProxy('POST /users/dns/set', { body })
}

export function removeRevendaDns(body: Record<string, unknown>) {
  return sigmaProxy('POST /users/dns/update', { body })
}

export function listBannedContacts(params?: Record<string, unknown>) {
  return sigmaProxy<SigmaBannedContact[]>('GET /users/banned-contacts', { params })
}

export function banContact(body: Record<string, unknown>) {
  return sigmaProxy('POST /users/banned-contacts', { body })
}

export function unbanContact(id: number | string) {
  return sigmaProxy('POST /users/banned-contacts/approve', { pathParams: { id }, body: {} })
}

export function renewMembership(userId: number | string, body: Record<string, unknown>) {
  return sigmaProxy('POST /users/membership/renew', { pathParams: { userId }, body })
}
