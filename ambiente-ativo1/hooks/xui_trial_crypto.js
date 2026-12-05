// Gestor XUI - Trial credential protection.
// Separate payload from native API credentials.

const KEY_FILE =
  '/opt/gestor-saas-multiagente/domain-v1/' +
  'xui-private/master.key'

function fail(code) {

  throw new Error(code)

}

function loadKey() {

  const raw = $os.readFile(KEY_FILE)

  const key = toString(raw)

  if (
    typeof key !== 'string' ||
    !/^[\x20-\x7E]{32}$/.test(key)
  ) {

    fail('INVALID_TRIAL_ENCRYPTION_KEY')

  }

  return key

}

function identifier(value) {

  if (
    typeof value !== 'string' ||
    !/^[A-Za-z0-9_-]{1,64}$/.test(value)
  ) {

    fail('INVALID_TRIAL_IDENTIFIER')

  }

  return value

}

function validateBinding(input) {

  if (
    !input ||
    typeof input !== 'object'
  ) {

    fail('INVALID_TRIAL_BINDING')

  }

  return {

    ownerId: identifier(input.ownerId),

    panelId: identifier(input.panelId),

    planId: identifier(input.planId),

    requestId: identifier(input.requestId)

  }

}

function validateCredentials(input) {

  if (
    !input ||
    typeof input !== 'object' ||
    typeof input.username !== 'string' ||
    !/^[A-Za-z0-9]{8,32}$/.test(
      input.username
    ) ||
    typeof input.password !== 'string' ||
    !/^[A-Za-z0-9]{12,64}$/.test(
      input.password
    )
  ) {

    fail('INVALID_TRIAL_CREDENTIALS')

  }

  return {

    username: input.username,

    password: input.password

  }

}

function encryptTrialCredentials(
  binding,
  credentials
) {

  const identity =
    validateBinding(binding)

  const secret =
    validateCredentials(credentials)

  const payload = JSON.stringify({

    version: 1,

    purpose: 'xui_trial_credentials',

    ...identity,

    ...secret

  })

  const encrypted =
    $security.encrypt(
      payload,
      loadKey()
    )

  if (
    typeof encrypted !== 'string' ||
    !encrypted ||
    encrypted.length > 16384
  ) {

    fail('TRIAL_ENCRYPTION_FAILED')

  }

  return encrypted

}

function decryptTrialCredentials(
  ciphertext,
  binding
) {

  const identity =
    validateBinding(binding)

  if (
    typeof ciphertext !== 'string' ||
    !ciphertext ||
    ciphertext.length > 16384
  ) {

    fail('INVALID_TRIAL_CIPHERTEXT')

  }

  let payload

  try {

    const decrypted =
      $security.decrypt(
        ciphertext,
        loadKey()
      )

    payload = JSON.parse(
      toString(decrypted)
    )

  } catch (_) {

    fail('TRIAL_DECRYPTION_FAILED')

  }

  if (
    !payload ||
    payload.version !== 1 ||
    payload.purpose !==
      'xui_trial_credentials' ||
    payload.ownerId !==
      identity.ownerId ||
    payload.panelId !==
      identity.panelId ||
    payload.planId !==
      identity.planId ||
    payload.requestId !==
      identity.requestId
  ) {

    fail('TRIAL_CREDENTIAL_BINDING_MISMATCH')

  }

  return validateCredentials(payload)

}

module.exports = {

  encryptTrialCredentials,

  decryptTrialCredentials

}
