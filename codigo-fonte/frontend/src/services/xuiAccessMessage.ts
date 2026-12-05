export interface AccessMessageData {
  username: string
  password: string
  expiresAt: number
  connections: number
  planName: string
  templateText?: string
  dns?: string
  timezone?: string
  planPrice?: number
  packageName?: string
  payUrl?: string
  isTrial?: boolean
  adultContent?: boolean
}

export function formatAccessMessage(
  data: AccessMessageData
): string {

  if (
    !data.username ||
    !data.password ||
    !Number.isSafeInteger(data.expiresAt) ||
    data.expiresAt <= 0 ||
    !Number.isInteger(data.connections) ||
    data.connections < 1
  ) {

    throw new Error('INVALID_ACCESS_DATA')

  }

  const expiry = new Date(
    data.expiresAt * 1000
  ).toLocaleString('pt-BR', {
    timeZone: data.timezone || 'America/Sao_Paulo'
  })

  const dns = (data.dns || '')
    .trim()
    .replace(/\/+$/, '')

  const variables: Record<string, string> = {

    username: data.username,

    password: data.password,

    package: data.packageName || data.planName,

    expires_at: expiry,

    connections: String(data.connections),

    dns,

    dns_host: dns
      .replace(/^https?:\/\//i, '')
      .replace(/\/+$/, ''),

    plan_price:
      typeof data.planPrice === 'number'
        ? data.planPrice.toFixed(2).replace('.', ',')
        : ''

  }

  if (typeof data.adultContent === 'boolean') {

    variables.adult_content = data.adultContent
      ? 'COMPLETO C/ ADULTOS'
      : 'COMPLETO S/ ADULTOS'

  }

  if (data.payUrl) {
    variables.pay_url = data.payUrl
  }

  const template = data.templateText?.trim()

  if (template) {

    const correctedTemplate =
      typeof data.adultContent === 'boolean'
        ? template.replace(
            /\bCOMPLETO\s+[CS]\s*\/\s*ADULTOS\b/gi,
            variables.adult_content
          )
        : template

    return correctedTemplate.replace(
      /\{([a-zA-Z0-9_]+)\}/g,
      (original, key: string) =>
        Object.prototype.hasOwnProperty.call(
          variables,
          key
        )
          ? variables[key]
          : original
    )

  }

  const message = [

    data.isTrial
      ? 'TESTE GERADO COM SUCESSO'
      : 'DADOS DE ACESSO',

    '',

    `Plano: ${data.planName}`,

    `Usuário: ${data.username}`,

    `Senha: ${data.password}`,

    `Vencimento: ${expiry}`,

    `Conexões: ${data.connections}`

  ]

  if (dns) {

    const username = encodeURIComponent(
      data.username
    )

    const password = encodeURIComponent(
      data.password
    )

    message.push(

      '',

      `DNS: ${dns}`,

      '',

      'Lista M3U:',

      `${dns}/get.php?username=${username}&password=${password}&type=m3u_plus&output=ts`,

      '',

      'Lista HLS:',

      `${dns}/get.php?username=${username}&password=${password}&type=m3u_plus&output=m3u8`

    )

  }

  return message.join('\n')

}
