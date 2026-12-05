import pb from '@/lib/pocketbase/client'

import {
  formatAccessMessage,
  type AccessMessageData
} from '@/services/xuiAccessMessage'

export interface ClientAccessResponse
  extends AccessMessageData {

  success: boolean
  code: string
  clientId: string
  remoteLineId: string
  remoteVerified: boolean
  enabled: boolean
  adminEnabled: boolean

}

export function currentAccessOwner(): string {

  const id = pb.authStore.record?.id

  return pb.authStore.isValid && id
    ? id
    : ''

}

export function subscribeAccessSession(
  callback: () => void
) {

  return pb.authStore.onChange(callback)

}

export async function recoverClientAccess(
  clientId: string
): Promise<ClientAccessResponse> {

  const owner = currentAccessOwner()

  if (!owner) {

    throw new Error(
      'Sua sessão expirou. Entre novamente.'
    )

  }

  if (!/^[a-z0-9]{15}$/.test(clientId)) {

    throw new Error(
      'Cadastro inválido.'
    )

  }

  try {

    const result =
      await pb.send<ClientAccessResponse>(
        '/backend/v1/xui/client-access',
        {
          method: 'POST',
          body: { clientId },
          requestKey: null,
          cache: 'no-store'
        }
      )

    if (currentAccessOwner() !== owner) {

      throw new Error('SESSION_CHANGED')

    }

    if (
      !result ||
      result.success !== true ||
      result.code !== 'CLIENT_ACCESS_VERIFIED' ||
      result.remoteVerified !== true ||
      result.clientId !== clientId ||
      typeof result.remoteLineId !== 'string' ||
      typeof result.username !== 'string' ||
      typeof result.password !== 'string'
    ) {

      throw new Error('INVALID_ACCESS_RESPONSE')

    }

    formatAccessMessage(result)

    return result

  } catch (error) {

    const err = error as {
      status?: number
      message?: string
      response?: {
        code?: string
      }
    }

    if (
      currentAccessOwner() !== owner ||
      err.status === 401
    ) {

      throw new Error(
        'Sua sessão expirou. Entre novamente.'
      )

    }

    if (err.status === 403) {

      throw new Error(
        'Você não possui permissão para consultar este acesso.'
      )

    }

    if (
      err.response?.code === 'CLIENT_DATA_CHANGED' ||
      err.response?.code === 'REMOTE_CREDENTIAL_MISMATCH'
    ) {

      throw new Error(
        'Os dados deste acesso foram alterados. Atualize o cadastro antes de continuar.'
      )

    }

    throw new Error(
      'Não foi possível recuperar os dados de acesso. Tente novamente.'
    )

  }

}
