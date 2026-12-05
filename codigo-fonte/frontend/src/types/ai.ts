export type LeadStage = 'NOVO' | 'CONTATO' | 'PROPOSTA' | 'NEGOCIACAO' | 'GANHO' | 'PERDIDO'

export interface CrmLead {
  id: string
  name: string
  whatsapp: string
  email: string
  source: string
  stage: LeadStage
  score: number
  qualified: boolean
  interest_plan: string
  estimated_value: number
  next_followup_at: string
  converted_client_id: string
  notes: string
  created: string
  updated: string
}

export interface LeadInteraction {
  id: string
  lead_id: string
  channel: string
  direction: 'IN' | 'OUT'
  kind: 'MESSAGE' | 'AI_RESPONSE' | 'STAGE_CHANGE' | 'NOTE'
  content: string
  author: string
  created: string
}

export interface SdrLog {
  id: string
  lead_id: string
  contact: string
  channel: string
  score: number
  qualified: boolean
  summary: string
  ai_response: string
  next_followup_at: string
  raw_analysis: string
  created: string
}

export interface AgentConversation {
  id: string
  contact_id: string
  contact_name: string
  contact_whatsapp: string
  agent_slug: string
  status: 'OPEN' | 'HANDOFF_HUMAN' | 'CLOSED'
  unread_count: number
  last_message_at: string
}

export interface AgentMessage {
  id: string
  conversation_id: string
  role: 'user' | 'assistant'
  content: string
  kind: string
  author_name: string
  created: string
}

export const LEAD_STAGES: { key: LeadStage; label: string; accent: string }[] = [
  { key: 'NOVO', label: 'Novo', accent: 'text-sky-400' },
  { key: 'CONTATO', label: 'Em contato', accent: 'text-violet-400' },
  { key: 'PROPOSTA', label: 'Proposta', accent: 'text-fuchsia-400' },
  { key: 'NEGOCIACAO', label: 'Negociação', accent: 'text-amber-400' },
  { key: 'GANHO', label: 'Ganho', accent: 'text-lime-400' },
  { key: 'PERDIDO', label: 'Perdido', accent: 'text-rose-400' },
]

export const AGENT_SLUGS = [
  { slug: 'vendas-atendente', label: 'Vendas', accent: 'orange' },
  { slug: 'suporte-atendente', label: 'Suporte', accent: 'violet' },
  { slug: 'financeiro-atendente', label: 'Financeiro', accent: 'lime' },
] as const
