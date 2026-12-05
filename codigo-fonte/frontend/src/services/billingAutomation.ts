import pb from '@/lib/pocketbase/client'

export type BillingTrigger = 'BEFORE_3D' | 'DUE_DAY' | 'SUSPENDED' | 'AFTER_3D'
export type BillingMessageStatus = 'ENVIADO' | 'PENDENTE' | 'ERRO'

export interface BillingTemplate {
  id: string
  trigger: BillingTrigger
  title: string
  body: string
  active: boolean
}

export interface BillingMessage {
  id: string
  trigger: BillingTrigger
  client_username: string
  client_name: string
  whatsapp: string
  message: string
  status: BillingMessageStatus
  error: string
  due_date: string
  sent_at: string
  created: string
}

export const BILLING_TRIGGER_LABELS: Record<BillingTrigger, string> = {
  BEFORE_3D: '3 dias antes do vencimento',
  DUE_DAY: 'No dia do vencimento',
  SUSPENDED: 'Produto suspenso',
  AFTER_3D: '3 dias após vencimento sem pagamento',
}

export const BILLING_STATUS_LABELS: Record<BillingMessageStatus, string> = {
  ENVIADO: 'Enviada',
  PENDENTE: 'Pendente',
  ERRO: 'Erro',
}

export async function getBillingTemplates(): Promise<BillingTemplate[]> {
  const res = await pb
    .collection('billing_templates')
    .getList<BillingTemplate>(1, 50, { sort: 'created' })
  return res.items
}

export async function updateBillingTemplate(
  id: string,
  data: Pick<BillingTemplate, 'title' | 'body' | 'active'>,
): Promise<BillingTemplate> {
  return pb.collection('billing_templates').update<BillingTemplate>(id, data)
}

export async function getBillingMessages(limit = 100): Promise<BillingMessage[]> {
  const res = await pb
    .collection('billing_messages')
    .getList<BillingMessage>(1, limit, { sort: '-created' })
  return res.items
}
