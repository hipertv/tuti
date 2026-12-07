import { ClientResponseError } from 'pocketbase'

export type FieldErrors = Record<string, string>

export function extractFieldErrors(error: unknown): FieldErrors {
  if (!(error instanceof ClientResponseError)) return {}
  const data = error.response?.data
  if (!data || typeof data !== 'object') return {}
  const errors: FieldErrors = {}
  for (const [field, detail] of Object.entries(data)) {
    if (
      detail &&
      typeof detail === 'object' &&
      'message' in detail &&
      typeof (detail as { message: unknown }).message === 'string'
    ) {
      errors[field] = (detail as { message: string }).message
    }
  }
  return errors
}

function humanizeAuthMessage(message: string): string {
  const normalized = message.toLowerCase()
  if (
    normalized.includes('failed to authenticate') ||
    normalized.includes('invalid login credentials') ||
    normalized.includes('invalid credentials') ||
    normalized.includes('authentication failed')
  ) {
    return 'E-mail ou senha incorretos. Verifique os dados e tente novamente.'
  }
  if (normalized.includes('account not found') || normalized.includes('no account')) {
    return 'Não existe conta para este e-mail. Cadastre-se ou confira o e-mail digitado.'
  }
  if (normalized.includes('email or password') || normalized.includes('senha')) {
    return 'E-mail ou senha incorretos. Verifique os dados e tente novamente.'
  }
  return message
}

export function getErrorMessage(error: unknown): string {
  if (!(error instanceof ClientResponseError)) {
    return error instanceof Error ? error.message : 'Ocorreu um erro inesperado.'
  }
  const msgs = Object.values(extractFieldErrors(error))
  if (msgs.length > 0) return msgs.map(humanizeAuthMessage).join(' ')
  if (error.status === 400 || error.status === 401 || error.status === 403) {
    return humanizeAuthMessage(
      typeof error.response?.message === 'string' && error.response.message
        ? error.response.message
        : error.message || 'Falha na autenticação.',
    )
  }
  return humanizeAuthMessage(error.message || 'Ocorreu um erro inesperado.')
}
