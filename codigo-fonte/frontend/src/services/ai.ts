import pb from '@/lib/pocketbase/client'

const BASE = '/backend/v1'

export type LlmProvider = 'GEMINI' | 'OPENAI'
// "NATIVO" não é um provedor cadastrável (não tem chave própria): é o
// gateway do Skip Cloud que responde quando o motor preferido não tem chave.
export type EffectiveProvider = LlmProvider | 'NATIVO'

export interface MotorStatus {
  configured: boolean
  model: string
}

export interface MotorsInfo {
  success: boolean
  provider: EffectiveProvider
  effective_provider: EffectiveProvider
  native_available: boolean
  motors: Record<LlmProvider, MotorStatus>
  evolution_configured: boolean
  audio_reply_enabled: boolean
  prompts: Record<'sdr' | 'vendas' | 'suporte' | 'financeiro', string>
}

export interface AiSettingsPayload {
  provider?: LlmProvider
  openai_api_key?: string
  openai_model?: string
  gemini_api_key?: string
  gemini_model?: string
  sdr_system_prompt?: string
  vendas_system_prompt?: string
  suporte_system_prompt?: string
  financeiro_system_prompt?: string
  evolution_api_url?: string
  evolution_api_key?: string
  evolution_instance?: string
  elevenlabs_api_key?: string
  audio_reply_enabled?: boolean
}

export async function getMotors(): Promise<MotorsInfo> {
  return (await pb.send(`${BASE}/ai/motors`, { method: 'GET' })) as MotorsInfo
}

export async function setProvider(
  provider: LlmProvider,
): Promise<{ success: boolean; message: string; key_configured: boolean }> {
  return (await pb.send(`${BASE}/ai/motors/provider`, { method: 'POST', body: { provider } })) as {
    success: boolean
    message: string
    key_configured: boolean
  }
}

export async function testMotor(payload: {
  provider: EffectiveProvider
  openai_api_key?: string
  gemini_api_key?: string
  model?: string
}): Promise<{ success: boolean; message: string }> {
  return (await pb.send(`${BASE}/ai/motors/test`, { method: 'POST', body: payload })) as {
    success: boolean
    message: string
  }
}

export async function saveMotors(
  payload: AiSettingsPayload,
): Promise<{ success: boolean; message: string }> {
  return (await pb.send(`${BASE}/ai/motors/save`, { method: 'POST', body: payload })) as {
    success: boolean
    message: string
  }
}

// ── Atendimento por áudio ───────────────────────────────────

export interface AudioReply {
  success: boolean
  transcript: string
  agent_slug: string
  response: string
  audio_base64: string | null
  message?: string
}

export async function sendAudioMessage(payload: {
  audio_base64: string
  agent_slug?: string
  reply_as_audio?: boolean
}): Promise<AudioReply> {
  return (await pb.send(`${BASE}/atendimento/audio`, {
    method: 'POST',
    body: payload,
  })) as AudioReply
}

// ── Checkout transparente Mercado Pago (cartão) ─────────────

export interface CardPaymentResult {
  success: boolean
  message: string
  payment_id?: string
  status_detail?: string
}

export async function payInvoiceWithCard(payload: {
  invoice_id: string
  card_token: string
  installments?: number
  payer_email?: string
  identification_type?: string
  identification_number?: string
}): Promise<CardPaymentResult> {
  return (await pb.send(`${BASE}/checkout/card`, {
    method: 'POST',
    body: payload,
  })) as CardPaymentResult
}

// ── Automações Evolution API ────────────────────────────────

export interface AutomationSendResult {
  success: boolean
  message: string
}

export type AutomationTemplate = 'fatura_vencendo' | 'cobranca' | 'confirmacao_pagamento'

export async function sendAutomation(payload: {
  template: AutomationTemplate
  to?: string
  invoice_id?: string
}): Promise<AutomationSendResult> {
  return (await pb.send(`${BASE}/automations/send`, {
    method: 'POST',
    body: payload,
  })) as AutomationSendResult
}

export async function testEvolution(): Promise<AutomationSendResult> {
  return (await pb.send(`${BASE}/automations/test`, {
    method: 'POST',
    body: {},
  })) as AutomationSendResult
}
