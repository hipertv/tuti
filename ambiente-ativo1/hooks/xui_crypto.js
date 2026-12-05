// Gestor XUI - Native Integration
// Internal credential encryption module.

const KEY_FILE =
  '/opt/gestor-saas-multiagente/domain-v1/' +
  'xui-private/master.key'

function loadMasterKey() {

  const raw = $os.readFile(KEY_FILE)
  const key = toString(raw)

  if (key.length !== 32) {
    throw new Error(
      'Invalid XUI encryption key'
    )
  }

  return key
}

function encryptCredentials(input) {

  if (!input || typeof input !== 'object') {
    throw new Error(
      'Invalid credential structure'
    )
  }

  if (
    typeof input.apiKey !== 'string' ||
    input.apiKey.length < 1 ||
    input.apiKey.length > 512
  ) {
    throw new Error('Invalid API key')
  }

  if (
    typeof input.accessCode !== 'string' ||
    !/^[A-Za-z0-9_-]{1,255}$/.test(
      input.accessCode
    )
  ) {
    throw new Error('Invalid access code')
  }

  if (
    typeof input.panelId !== 'string' ||
    !/^[A-Za-z0-9_-]{1,64}$/.test(
      input.panelId
    )
  ) {
    throw new Error('Invalid panel identifier')
  }

  const payload = JSON.stringify({
    version: 1,
    panelId: input.panelId,
    apiKey: input.apiKey,
    accessCode: input.accessCode
  })

  return $security.encrypt(
    payload,
    loadMasterKey()
  )
}

function decryptCredentials(ciphertext, panelId) {

  if (
    typeof ciphertext !== 'string' ||
    !ciphertext
  ) {
    throw new Error('Invalid encrypted data')
  }

  const decoded = $security.decrypt(
    ciphertext,
    loadMasterKey()
  )

  const payload = JSON.parse(
    toString(decoded)
  )

  if (
    payload.version !== 1 ||
    payload.panelId !== panelId ||
    typeof payload.apiKey !== 'string' ||
    typeof payload.accessCode !== 'string'
  ) {
    throw new Error(
      'Invalid credential payload'
    )
  }

  return {
    apiKey: payload.apiKey,
    accessCode: payload.accessCode
  }
}

module.exports = {
  encryptCredentials,
  decryptCredentials
}
