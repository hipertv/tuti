import pb from '@/lib/pocketbase/client'

import type {
  XuiDurationUnit
} from '@/services/xuiPlans'

export type XuiClientStatus =
  | 'ACTIVE'
  | 'EXPIRED'
  | 'BLOCKED'
  | 'REMOTE_MISSING'
  | 'DIVERGENT'

export type XuiClientSyncStatus =
  | 'pending'
  | 'verified'
  | 'divergent'
  | 'remote_missing'

export interface XuiNativeClient {

  id: string

  remoteLineId: string

  remotePackageId: string

  panelId: string

  serverName: string

  planId: string

  planName: string

  planPrice: number | null

  username: string

  name: string

  whatsapp: string

  telegram: string

  email: string

  notes: string

  connections: number

  isTrial: boolean

  enabled: boolean

  adminEnabled: boolean

  adultContent: boolean

  notifyExpiry: boolean

  expiresAt: number

  expiresIso: string

  status: XuiClientStatus

  syncStatus: XuiClientSyncStatus

  lastSyncAt: string

  source:
    | 'quick_test'
    | 'manual_create'
    | 'remote_import'

  created: string

  updated: string

  renewalWriteEnabled: boolean

}

export interface XuiClientContact {

  name?: string

  whatsapp?: string

  telegram?: string

  email?: string

  notes?: string

  notifyExpiry?: boolean

}

export interface XuiRenewalOption {

  id: string

  name: string

  durationValue: number

  durationUnit: XuiDurationUnit

  connections: number

  price: number

  configuredCredits: number

  remotePackageId: string

  adultContent: boolean

  executionStatus:
    | 'pending'
    | 'verified'
    | 'blocked'

  writeEnabled: boolean

}

interface BaseResponse {

  success: boolean

  code: string

}

export interface XuiClientList
  extends BaseResponse {

  records: XuiNativeClient[]

  count: number

  hasMore: boolean

  limit: number

  offset: number

}

interface ClientResponse
  extends BaseResponse {

  client: XuiNativeClient

}

export interface XuiRenewalOptions
  extends BaseResponse {

  client: XuiNativeClient

  options: XuiRenewalOption[]

  hasMore: boolean

  writeEnabled: boolean

  requiresRemoteValidation: boolean

}

const messages: Record<string, string> = {

  AUTHENTICATION_REQUIRED:
    'Sua sessão expirou. Entre novamente.',

  ACCESS_DENIED:
    'Você não possui permissão para esta operação.',

  INVALID_RECORD_ID:
    'Cliente inválido.',

  INVALID_PAGINATION:
    'Paginação inválida.',

  INVALID_CONTACT_INPUT:
    'Confira os dados cadastrais.',

  CONTACT_FIELD_NOT_ALLOWED:
    'Este campo não pode ser alterado aqui.',

  INVALID_CONTACT_FIELD:
    'Confira os campos informados.',

  INVALID_NOTIFICATION_OPTION:
    'Configuração de notificação inválida.',

  INVALID_WHATSAPP:
    'Informe o WhatsApp com DDI e DDD.',

  INVALID_EMAIL:
    'Informe um e-mail válido.',

  WHATSAPP_REQUIRED_FOR_NOTIFICATIONS:
    'Cadastre o WhatsApp antes de ativar notificações.',

  CLIENT_ACTION_NOT_ALLOWED:
    'Esta operação ainda não está disponível.',

  XUI_CLIENT_OPERATION_FAILED:
    'Não foi possível concluir a operação.',

  INVALID_CLIENT_RESPONSE:
    'O servidor retornou uma resposta inválida.'

}

function identity(): string {

  const id = pb.authStore.record?.id

  if (!pb.authStore.isValid || !id) {

    throw new Error(
      'AUTHENTICATION_REQUIRED'
    )

  }

  return id

}

function validateId(id: string): string {

  if (!/^[A-Za-z0-9_-]{1,64}$/.test(id)) {

    throw new Error(
      'INVALID_RECORD_ID'
    )

  }

  return id

}

function validatePagination(
  limit: number,
  offset: number
): void {

  if (
    !Number.isInteger(limit) ||
    limit < 1 ||
    limit > 100 ||
    !Number.isInteger(offset) ||
    offset < 0 ||
    offset > 1000000
  ) {

    throw new Error(
      'INVALID_PAGINATION'
    )

  }

}

function translatedError(error: unknown): Error {

  const err = error as {

    status?: number

    response?: {
      code?: string
    }

    message?: string

  }

  const code =
    err?.response?.code ??
    err?.message ??
    ''

  if (messages[code]) {

    return new Error(
      messages[code]
    )

  }

  if (err?.status === 401) {

    return new Error(
      messages.AUTHENTICATION_REQUIRED
    )

  }

  if (err?.status === 403) {

    return new Error(
      messages.ACCESS_DENIED
    )

  }

  return new Error(
    'Não foi possível consultar os clientes XUI.'
  )

}

async function request<T extends BaseResponse>(
  body: Record<string, unknown>,
  expectedCode: string
): Promise<T> {

  try {

    const scope = identity()

    const response = await pb.send<T>(
      '/backend/v1/xui/clients',
      {

        method: 'POST',

        body,

        requestKey: null

      }
    )

    if (identity() !== scope) {

      throw new Error(
        'AUTHENTICATION_REQUIRED'
      )

    }

    if (
      !response ||
      response.success !== true ||
      response.code !== expectedCode
    ) {

      throw new Error(
        response?.code ||
        'INVALID_CLIENT_RESPONSE'
      )

    }

    return response

  } catch (error) {

    throw translatedError(error)

  }

}

export async function listXuiClients(
  limit = 100,
  offset = 0
): Promise<XuiClientList> {

  validatePagination(limit, offset)

  const result = await request<XuiClientList>(
    {

      action: 'list',

      limit,

      offset

    },

    'XUI_CLIENTS_OK'
  )

  if (
    !Array.isArray(result.records) ||
    result.count !== result.records.length ||
    result.limit !== limit ||
    result.offset !== offset
  ) {

    throw new Error(
      messages.INVALID_CLIENT_RESPONSE
    )

  }

  return result

}

export async function getXuiClient(
  clientId: string
): Promise<XuiNativeClient> {

  const result = await request<ClientResponse>(
    {

      action: 'detail',

      clientId: validateId(clientId)

    },

    'XUI_CLIENT_DETAIL_OK'
  )

  if (result.client?.id !== clientId) {

    throw new Error(
      messages.INVALID_CLIENT_RESPONSE
    )

  }

  return result.client

}

export async function updateXuiClientContact(
  clientId: string,
  input: XuiClientContact
): Promise<XuiNativeClient> {

  const contact: XuiClientContact = {}

  if (input.name !== undefined) {
    contact.name = input.name
  }

  if (input.whatsapp !== undefined) {
    contact.whatsapp = input.whatsapp
  }

  if (input.telegram !== undefined) {
    contact.telegram = input.telegram
  }

  if (input.email !== undefined) {
    contact.email = input.email
  }

  if (input.notes !== undefined) {
    contact.notes = input.notes
  }

  if (input.notifyExpiry !== undefined) {
    contact.notifyExpiry = input.notifyExpiry
  }

  const result = await request<ClientResponse>(
    {

      action: 'updateContact',

      clientId: validateId(clientId),

      contact

    },

    'XUI_CLIENT_CONTACT_SAVED'
  )

  if (result.client?.id !== clientId) {

    throw new Error(
      messages.INVALID_CLIENT_RESPONSE
    )

  }

  return result.client

}

export async function getXuiRenewalOptions(
  clientId: string,
  limit = 100,
  offset = 0
): Promise<XuiRenewalOptions> {

  validatePagination(limit, offset)

  const result =
    await request<XuiRenewalOptions>(
      {

        action: 'renewalOptions',

        clientId: validateId(clientId),

        limit,

        offset

      },

      'XUI_RENEWAL_OPTIONS_OK'
    )

  if (
    result.client?.id !== clientId ||
    !Array.isArray(result.options)
  ) {

    throw new Error(
      messages.INVALID_CLIENT_RESPONSE
    )

  }

  return result

}

export function formatXuiClientExpiry(
  epoch: number
): string {

  if (
    !Number.isFinite(epoch) ||
    epoch <= 0
  ) {

    return 'Indefinido'

  }

  return new Intl.DateTimeFormat(
    'pt-BR',
    {

      timeZone: 'America/Sao_Paulo',

      day: '2-digit',

      month: '2-digit',

      year: 'numeric',

      hour: '2-digit',

      minute: '2-digit'

    }
  ).format(new Date(epoch * 1000))

}

export function formatXuiClientMoney(
  amount: number
): string {

  return new Intl.NumberFormat(
    'pt-BR',
    {

      style: 'currency',

      currency: 'BRL'

    }
  ).format(amount)

}
