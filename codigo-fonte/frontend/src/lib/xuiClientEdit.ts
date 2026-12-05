const ALPHABET =
  'ABCDEFGHIJKLMNOPQRSTUVWXYZ' +
  'abcdefghijklmnopqrstuvwxyz' +
  '0123456789'

export function generateClientPassword(
  length = 24
): string {

  if (
    !Number.isInteger(length) ||
    length < 12 ||
    length > 64
  ) {
    throw new Error('Comprimento de senha inválido.')
  }

  const limit = 256 - (256 % ALPHABET.length)

  let password = ''

  while (password.length < length) {

    const bytes = crypto.getRandomValues(
      new Uint8Array(32)
    )

    for (const value of bytes) {

      if (value >= limit) continue

      password += ALPHABET[
        value % ALPHABET.length
      ]

      if (password.length === length) break

    }

  }

  return password

}

export function clientExpiryInput(
  epoch: number,
  timezone = 'America/Sao_Paulo'
): string {

  if (
    !Number.isSafeInteger(epoch) ||
    epoch <= 0
  ) return ''

  const parts = new Intl.DateTimeFormat(
    'en-CA',
    {
      timeZone: timezone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23'
    }
  ).formatToParts(
    new Date(epoch * 1000)
  )

  const values = Object.fromEntries(
    parts.map(part => [
      part.type,
      part.value
    ])
  )

  return (
    `${values.year}-${values.month}-${values.day}` +
    `T${values.hour}:${values.minute}:${values.second}`
  )

}
