// Gestor XUI - Native server registration.
// No write operations are sent to XUI.

function text(value, max, required) {

  if (typeof value !== 'string') {
    throw new Error('INVALID_CONFIGURATION')
  }

  const result = value.trim()

  if (
    result.length > max ||
    (required && !result)
  ) {
    throw new Error('INVALID_CONFIGURATION')
  }

  return result

}

function number(value, max) {

  if (
    !Number.isSafeInteger(value) ||
    value < 0 ||
    value > max
  ) {
    throw new Error('INVALID_CONFIGURATION')
  }

  return value

}

function boolean(value) {

  if (typeof value !== 'boolean') {
    throw new Error('INVALID_CONFIGURATION')
  }

  return value

}

function choice(value, options) {

  if (!options.includes(value)) {
    throw new Error('INVALID_CONFIGURATION')
  }

  return value

}

function normalizeEndpoint(value) {

  let endpoint = text(value, 500, true)

  if (!endpoint.includes('://')) {
    endpoint = 'http://' + endpoint
  }

  const match = endpoint.match(
    /^(https?):\/\/(\[[0-9a-f:]+\]|[a-z0-9.-]+)(?::([0-9]{1,5}))?\/([A-Za-z0-9_-]{1,255})\/?$/i
  )

  if (!match) {
    throw new Error('INVALID_ENDPOINT')
  }

  const protocol = match[1].toLowerCase()
  const host = match[2].toLowerCase()
  const port = match[3] || ''

  if (
    port &&
    (Number(port) < 1 || Number(port) > 65535)
  ) {
    throw new Error('INVALID_ENDPOINT')
  }

  const origin =
    protocol + '://' + host +
    (port ? ':' + Number(port) : '')

  return {
    origin: origin,
    endpoint: origin + '/' + match[4] + '/',
    accessCode: match[4],
    allowHttp: protocol === 'http'
  }

}

function normalizeDns(value) {

  let dns = text(value, 500, false)

  if (!dns) return ''

  if (!dns.includes('://')) {
    dns = 'http://' + dns
  }

  const match = dns.match(
    /^(https?):\/\/(\[[0-9a-f:]+\]|[a-z0-9.-]+)(?::([0-9]{1,5}))?\/?$/i
  )

  if (!match) {
    throw new Error('INVALID_DNS')
  }

  if (
    match[3] &&
    (Number(match[3]) < 1 ||
     Number(match[3]) > 65535)
  ) {
    throw new Error('INVALID_DNS')
  }

  return dns.replace(/\/$/, '')

}

function validateConfiguration(input) {

  const groupId = text(input.groupId, 19, true)

  if (!/^[1-9][0-9]{0,18}$/.test(groupId)) {
    throw new Error('INVALID_GROUP')
  }

  const endpoint = normalizeEndpoint(
    input.endpoint
  )

  const dns = text(
    input.randomDns, 8000, false
  )
    .split(/\r?\n/)
    .map(item => item.trim())
    .filter(Boolean)
    .map(normalizeDns)

  const randomDns = Array.from(new Set(dns))

  if (randomDns.length > 30) {
    throw new Error('INVALID_DNS')
  }

  const singleReseller = boolean(
    input.singleReseller
  )

  const singleResellerId = text(
    input.singleResellerId,
    100,
    singleReseller
  )

  const config = {

    name: text(input.name, 150, true),

    endpoint: endpoint,

    apiKey: text(input.apiKey, 512, true),

    groupId: groupId,

    accessType: choice(
      input.accessType,
      ['admin', 'reseller']
    ),

    apiVersion: choice(
      input.apiVersion,
      ['1', '2']
    ),

    useProxy: boolean(input.useProxy),

    displayOrder: number(
      input.displayOrder, 1000000
    ),

    visibility: choice(
      input.visibility,
      ['active', 'inactive', 'hidden']
    ),

    timezone: text(
      input.timezone, 100, false
    ),

    saveAction: 'save_only',

    primaryDns: normalizeDns(
      input.primaryDns
    ),

    randomDns: randomDns,

    defaultPassword: text(
      input.defaultPassword, 255, false
    ),

    trialTemplate: text(
      input.trialTemplate, 20000, false
    ),

    templateLanguage: text(
      input.templateLanguage, 30, false
    ),

    billMembershipClients: boolean(
      input.billMembershipClients
    ),

    connectionsToDiscount: number(
      input.connectionsToDiscount,
      1000000
    ),

    singleReseller: singleReseller,

    singleResellerId: singleReseller
      ? singleResellerId
      : '',

    allowRestreamer: boolean(
      input.allowRestreamer
    ),

    allowBulkMigration: boolean(
      input.allowBulkMigration
    ),

    allowMultiServer: boolean(
      input.allowMultiServer
    ),

    maxClientConnections: number(
      input.maxClientConnections,
      1000000
    ),

    maxServerClients: number(
      input.maxServerClients,
      100000000
    )

  }

  // Proxy must not bypass the native gateway.
  if (config.useProxy) {
    throw new Error('PROXY_NOT_IMPLEMENTED')
  }

  return config

}

function encryptDefaultPassword(
  panelId,
  password
) {

  if (!password) return ''

  const key = toString(
    $os.readFile(
      '/opt/gestor-saas-multiagente/domain-v1/' +
      'xui-private/master.key'
    )
  )

  if (key.length !== 32) {
    throw new Error('INVALID_ENCRYPTION_KEY')
  }

  const encrypted = $security.encrypt(
    JSON.stringify({
      version: 1,
      purpose: 'xui_default_password',
      panelId: panelId,
      password: password
    }),
    key
  )

  if (
    typeof encrypted !== 'string' ||
    !encrypted ||
    encrypted.length > 8192
  ) {
    throw new Error('ENCRYPTION_FAILED')
  }

  return encrypted

}

function registerPanel(app, input) {

  const config = validateConfiguration(input)

  const executor = require(
    __hooks + '/xui_preflight_executor.js'
  )

  const crypto = require(
    __hooks + '/xui_crypto.js'
  )

  // Always verify again on the backend.
  // No database transaction during network I/O.

  const result = executor.executeRequest({

    endpoint: config.endpoint.endpoint,

    apiKey: config.apiKey,

    allowHttp: config.endpoint.allowHttp

  })

  if (
    result.success !== true ||
    result.connectionVerified !== true ||
    result.code !== 'XUI_HANDSHAKE_OK' ||
    !Array.isArray(result.groups)
  ) {
    throw new Error('CONNECTION_NOT_VERIFIED')
  }

  const group = result.groups.find(
    item => item.id === config.groupId
  )

  if (
    !group ||
    typeof group.name !== 'string' ||
    !group.name.trim() ||
    group.name.length > 255
  ) {
    throw new Error('GROUP_NOT_CONFIRMED')
  }

  let createdId = ''

  app.runInTransaction(tx => {

    const existing = tx.findRecordsByFilter(
      'xui_panels',
      'base_url = {:origin}',
      '',
      1000,
      0,
      { origin: config.endpoint.origin }
    )

    for (const current of existing) {

      const reference =
        current.getString('credential_ref')

      if (!reference) {
        throw new Error('DUPLICATE_PANEL')
      }

      const currentCredential =
        tx.findRecordById(
          'xui_credentials',
          reference
        )

      if (
        currentCredential.getString('panel') !==
          current.id ||
        currentCredential.getInt('key_version') !== 1
      ) {
        throw new Error('DUPLICATE_PANEL')
      }

      const decoded =
        crypto.decryptCredentials(
          currentCredential.getString('ciphertext'),
          current.id
        )

      if (
        decoded.apiKey === config.apiKey &&
        decoded.accessCode ===
          config.endpoint.accessCode
      ) {
        throw new Error('DUPLICATE_PANEL')
      }

    }


    const panel = new Record(
      tx.findCollectionByNameOrId(
        'xui_panels'
      )
    )

    panel.set('name', config.name)

    panel.set(
      'base_url',
      config.endpoint.origin
    )

    panel.set(
      'api_type',
      config.accessType
    )

    panel.set(
      'connection_status',
      'CONNECTION_VERIFIED'
    )

    panel.set(
      'last_verified_at',
      new Date().toISOString()
    )

    // Keep operational access disabled until
    // actual capabilities are verified.

    panel.set('enabled', false)
    panel.set('auto_sync_enabled', false)
    panel.set('sync_interval_minutes', 15)

    tx.save(panel)

    const encrypted =
      crypto.encryptCredentials({

        panelId: panel.id,

        apiKey: config.apiKey,

        accessCode:
          config.endpoint.accessCode

      })

    if (
      typeof encrypted !== 'string' ||
      !encrypted ||
      encrypted.length > 8192
    ) {
      throw new Error('ENCRYPTION_FAILED')
    }

    const credential = new Record(
      tx.findCollectionByNameOrId(
        'xui_credentials'
      )
    )

    credential.set('panel', panel.id)

    credential.set(
      'ciphertext',
      encrypted
    )

    credential.set('key_version', 1)

    tx.save(credential)

    const settings = new Record(
      tx.findCollectionByNameOrId(
        'xui_panel_configuration'
      )
    )

    const fields = {

      panel: panel.id,

      group_id: config.groupId,

      group_name: group.name,

      access_type: config.accessType,

      api_version: config.apiVersion,

      use_proxy: config.useProxy,

      display_order: config.displayOrder,

      visibility: config.visibility,

      timezone: config.timezone,

      save_action: config.saveAction,

      primary_dns: config.primaryDns,

      random_dns: config.randomDns,

      default_password_ciphertext:
        encryptDefaultPassword(
          panel.id,
          config.defaultPassword
        ),

      trial_template:
        config.trialTemplate,

      template_language:
        config.templateLanguage,

      bill_membership_clients:
        config.billMembershipClients,

      connections_to_discount:
        config.connectionsToDiscount,

      single_reseller:
        config.singleReseller,

      single_reseller_id:
        config.singleResellerId,

      allow_restreamer:
        config.allowRestreamer,

      allow_bulk_migration:
        config.allowBulkMigration,

      allow_multi_server:
        config.allowMultiServer,

      max_client_connections:
        config.maxClientConnections,

      max_server_clients:
        config.maxServerClients

    }

    Object.keys(fields).forEach(field => {

      settings.set(field, fields[field])

    })

    tx.save(settings)

    panel.set(
      'credential_ref',
      credential.id
    )

    tx.save(panel)

    createdId = panel.id

  })

  return {

    success: true,

    data: {

      id: createdId,

      name: config.name,

      status: 'CONNECTION_VERIFIED',

      groupId: config.groupId,

      groupName: group.name,

      enabled: false,

      autoSyncEnabled: false

    }

  }

}

module.exports = {

  normalizeEndpoint,

  normalizeDns,

  validateConfiguration,

  registerPanel

}
