import pb from '@/lib/pocketbase/client'
import type { Settings } from '@/types/iptv'

export interface TestConnectionPayload {
  sigma_api_url?: string
  sigma_api_key?: string
  sigma_panel_token?: string
  sigma_domain?: string
  sigma_master_user?: string
  sigma_password?: string
  sigma_auth_mode?: 'token' | 'credentials'
}

export interface SyncStats {
  servers: number
  plans: number
  resellers: number
  clients: number
  clientsRemoved?: number
  serversRemoved?: number
  plansRemoved?: number
  resellersRemoved?: number
  errors: string[]
}

export interface SyncResponse {
  success: boolean
  message: string
  stats: SyncStats
  last_sync_at: string
}

export async function getSettings(): Promise<Settings | null> {
  try {
    const list = await pb.collection('settings').getList<Settings>(1, 1)
    return list.items[0] || null
  } catch (err) {
    console.error('Erro ao buscar configurações:', err)
    return null
  }
}

export async function saveSettings(id: string, data: Partial<Settings>): Promise<Settings> {
  if (id) {
    return await pb.collection('settings').update<Settings>(id, data)
  } else {
    return await pb.collection('settings').create<Settings>(data)
  }
}

export interface TestConnectionResponse {
  success: boolean
  statusCode?: number
  message: string
  data?: any
  tried?: Array<{ base?: string; endpoint?: string; status?: number }>
}

export async function testSigmaConnection(payload: TestConnectionPayload) {
  try {
    return await pb.send<TestConnectionResponse>('/backend/v1/sigma/test-connection', {
      method: 'POST',
      body: payload,
    })
  } catch (err: any) {
    // A rota pode falhar no nível do PocketBase (ex.: 400 sem settings,
    // 401 de sessão expirada, rede). Preserva código HTTP + mensagem real.
    const status: number | undefined =
      err?.status ?? err?.response?.status ?? err?.data?.code ?? undefined
    const apiMessage: string =
      err?.response?.message || err?.data?.message || err?.message || 'Falha de comunicação'
    return {
      success: false,
      statusCode: status,
      message: apiMessage,
      data: err?.data ?? undefined,
    }
  }
}

export async function triggerSigmaSync() {
  return await pb.send<SyncResponse>('/backend/v1/sigma/sync', {
    method: 'POST',
  })
}

export async function markDemoDataAsExample() {
  return await pb.send<{ success: boolean; message: string; stats: any }>(
    '/backend/v1/sigma/mark-example-data',
    {
      method: 'POST',
    },
  )
}
