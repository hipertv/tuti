// Gestor XUI - Native API transport.
// Read-only operations.

const OPERATIONS = Object.freeze({
  account: 'user_info',
  clients: 'get_lines',
  client: 'get_line',
  resellers: 'get_users',
  reseller: 'get_user',
  packages: 'get_packages',
  bouquets: 'get_bouquets',
  servers: 'get_servers'
})

const LIST_ACTIONS = Object.freeze([
  'get_lines',
  'get_users',
  'get_packages',
  'get_bouquets',
  'get_servers'
])

function validateBaseUrl(value) {

  if (typeof value !== 'string') {
    throw new Error('Invalid panel URL')
  }

  const url = value.trim().replace(/\/+$/, '')

  const match = url.match(
    /^https:\/\/([A-Za-z0-9.-]+)(?::([0-9]{1,5}))?$/
  )

  if (!match) {
    throw new Error('HTTPS panel origin required')
  }

  const hostname = match[1].toLowerCase()

  if (
    !hostname.includes('.') ||
    !/[a-z]/.test(hostname) ||
    hostname.endsWith('.local') ||
    hostname.endsWith('.localhost') ||
    hostname.endsWith('.internal') ||
    hostname.endsWith('.test') ||
    hostname.includes('..')
  ) {
    throw new Error('Invalid public hostname')
  }

  if (match[2]) {
    const port = Number(match[2])

    if (port < 1 || port > 65535) {
      throw new Error('Invalid panel port')
    }
  }

  return url
}

function encodeForm(fields) {

  const pairs = []

  for (const key of Object.keys(fields)) {

    pairs.push(
      encodeURIComponent(key) + '=' +
      encodeURIComponent(String(fields[key]))
    )

  }

  return pairs.join('&')
}

function buildRequest(panel, credentials, operation, params) {

  if (!Object.prototype.hasOwnProperty.call(
    OPERATIONS, operation
  )) {
    throw new Error('Operation not allowed')
  }

  if (!panel || !credentials) {
    throw new Error('Invalid panel configuration')
  }

  if (
    panel.apiType !== 'admin' &&
    panel.apiType !== 'reseller'
  ) {
    throw new Error('Invalid API type')
  }

  if (
    typeof credentials.accessCode !== 'string' ||
    !/^[A-Za-z0-9_-]{1,255}$/.test(
      credentials.accessCode
    )
  ) {
    throw new Error('Invalid access code')
  }

  if (
    typeof credentials.apiKey !== 'string' ||
    !credentials.apiKey.length ||
    credentials.apiKey.length > 512
  ) {
    throw new Error('Invalid API key')
  }

  const origin = validateBaseUrl(panel.baseUrl)

  const action = OPERATIONS[operation]

  const fields = {
    action: action,
    api_key: credentials.apiKey
  }

  const input = params || {}

  for (const key of Object.keys(input)) {

    if (!['id', 'start', 'limit'].includes(key)) {
      throw new Error('Unsupported parameter')
    }

  }

  if (
    operation === 'client' ||
    operation === 'reseller'
  ) {

    const id = Number(input.id)

    if (!Number.isSafeInteger(id) || id < 1) {
      throw new Error('Invalid record ID')
    }

    fields.id = id
  }

  if (LIST_ACTIONS.includes(action)) {

    const start = Number(input.start || 0)

    const limit = Number(
      input.limit === undefined
        ? 25 : input.limit
    )

    if (
      !Number.isSafeInteger(start) ||
      start < 0
    ) {
      throw new Error('Invalid pagination offset')
    }

    if (
      !Number.isSafeInteger(limit) ||
      limit < 1 ||
      limit > 100
    ) {
      throw new Error('Invalid page size')
    }

    fields.start = start
    fields.limit = limit
  }

  return {
    url: origin + '/' +
      credentials.accessCode + '/',
    method: 'POST',
    timeout: 10,
    headers: {
      'Content-Type':
        'application/x-www-form-urlencoded',
      'Accept': 'application/json'
    },
    body: encodeForm(fields)
  }
}

function classifyResponse(statusCode, payload, operation) {

  if (statusCode === 401 || statusCode === 403) {
    return {
      ok: false,
      code: 'ACCESS_DENIED'
    }
  }

  if (statusCode === 429) {
    return {
      ok: false,
      code: 'RATE_LIMITED'
    }
  }

  if (statusCode !== 200) {
    return {
      ok: false,
      code: 'UPSTREAM_HTTP_ERROR'
    }
  }

  if (!payload || typeof payload !== 'object') {
    return {
      ok: false,
      code: 'INVALID_RESPONSE'
    }
  }

  if (payload.status === 'STATUS_NO_PERMISSIONS') {
    return {
      ok: false,
      code: 'ACCESS_DENIED'
    }
  }

  if (
    payload.status === 'STATUS_SUCCESS' ||
    payload.status === 'STATUS_SUCCESS_MULTI'
  ) {

    return {
      ok: true,
      code: 'SUCCESS'
    }

  }

  if (
    Object.prototype.hasOwnProperty.call(
      OPERATIONS, operation
    ) &&
    LIST_ACTIONS.includes(OPERATIONS[operation]) &&
    Array.isArray(payload.data) &&
    payload.status === undefined &&
    payload.recordsTotal !== undefined &&
    payload.recordsTotal !== null &&
    Number.isSafeInteger(
      Number(payload.recordsTotal)
    ) &&
    Number(payload.recordsTotal) >= 0
  ) {

    return {
      ok: true,
      code: 'SUCCESS',
      count: payload.data.length,
      total: Number(payload.recordsTotal)
    }

  }

  return {
    ok: false,
    code: 'XUI_RESPONSE_REJECTED'
  }
}

module.exports = {
  validateBaseUrl,
  buildRequest,
  classifyResponse
}
