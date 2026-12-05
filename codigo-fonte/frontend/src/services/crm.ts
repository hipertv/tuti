import pb from '@/lib/pocketbase/client'
import type { CrmLead, LeadInteraction, SdrLog } from '@/types/ai'

const BASE = '/backend/v1/sdr'

async function callRoute<T>(path: string, payload?: unknown): Promise<T> {
  return (await pb.send(path, { method: 'POST', body: payload ?? {} })) as T
}

export async function getLeads(filter = '', sort = '-created'): Promise<CrmLead[]> {
  return await pb.collection('crm_leads').getFullList<CrmLead>({ filter, sort })
}

export async function getLeadInteractions(leadId: string): Promise<LeadInteraction[]> {
  return await pb
    .collection('lead_interactions')
    .getFullList<LeadInteraction>({ filter: `lead_id = "${leadId}"`, sort: 'created' })
}

export async function getSdrLogs(filter = '', sort = '-created', limit = 50): Promise<SdrLog[]> {
  const res = await pb.collection('sdr_logs').getList<SdrLog>(1, limit, { filter, sort })
  return res.items
}

export async function createLead(data: Partial<CrmLead>): Promise<CrmLead> {
  return await pb.collection('crm_leads').create<CrmLead>(data)
}

export async function updateLead(id: string, data: Partial<CrmLead>): Promise<CrmLead> {
  return await pb.collection('crm_leads').update<CrmLead>(id, data)
}

export async function deleteLead(id: string): Promise<void> {
  await pb.collection('crm_leads').delete(id)
}

/** Envia a mensagem do lead para o SDR de IA (qualificação + resposta). */
export async function sendLeadMessage(payload: {
  lead_id?: string
  name?: string
  whatsapp?: string
  email?: string
  interest_plan?: string
  estimated_value?: number
  source?: string
  message: string
}): Promise<{
  success: boolean
  lead: CrmLead
  ai_response: string
  analysis: SdrAnalysis | null
  message?: string
}> {
  return await callRoute(`${BASE}/lead-message`, payload)
}

export interface SdrAnalysis {
  score?: number
  qualified?: boolean
  stage?: string
  next_followup_at?: string
  summary?: string
}

/** Converte um lead qualificado em cliente. */
export async function convertLead(payload: {
  lead_id: string
  username: string
  password?: string
}): Promise<{ success: boolean; message: string; client_id?: string }> {
  return await callRoute(`${BASE}/lead-convert`, payload)
}
