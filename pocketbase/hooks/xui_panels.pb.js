// Gestor XUI - Private panel registration
// Sem requisições upstream executadas diretamente aqui.
// Proteção de segurança: validação de menor privilégio, headers no-store, sem IDs estáticos.

routerAdd('GET', '/backend/v1/xui/panels', (e) => {
  if (!e.auth) {
    return e.json(401, {
      success: false,
      message: 'Autenticacao obrigatoria',
    })
  }

  // Validação segura de coleção de autenticação sem ID de usuário estático hardcoded
  if (e.auth.collection().name !== 'users') {
    return e.json(403, {
      success: false,
      message: 'Acesso restrito a usuarios autorizados',
    })
  }

  e.response.header().set('Cache-Control', 'no-store')

  try {
    const records = e.app.findRecordsByFilter('xui_panels', '', '-created', 100, 0)

    const panels = records.map((record) => ({
      id: record.id,
      name: record.getString('name'),
      apiType: record.getString('api_type'),
      masterUsername: record.getString('master_username'),
      hasCredentials: !!record.getString('credential_ref'),
      version: record.getString('xui_version'),
      build: record.getString('xui_build'),
      status: record.getString('connection_status'),
      enabled: record.getBool('enabled'),
      autoSyncEnabled: record.getBool('auto_sync_enabled'),
      lastVerifiedAt: record.getString('last_verified_at'),
    }))

    return e.json(200, {
      success: true,
      data: panels,
    })
  } catch (err) {
    return e.json(200, {
      success: true,
      data: [],
    })
  }
})

routerAdd(
  'POST',
  '/backend/v1/xui/panels/create',
  (e) => {
    e.response.header().set('Cache-Control', 'no-store')

    if (!e.auth) {
      return e.json(401, {
        success: false,
        code: 'AUTHENTICATION_REQUIRED',
      })
    }

    if (e.auth.collection().name !== 'users') {
      return e.json(403, {
        success: false,
        code: 'ACCESS_DENIED',
      })
    }

    let body

    try {
      body = new DynamicModel({
        name: '',
        endpoint: '',
        apiKey: '',
        groupId: '',
        accessType: '',
        apiVersion: '1',
        useProxy: false,
        displayOrder: 0,
        visibility: 'active',
        timezone: '',
        primaryDns: '',
        randomDns: '',
        defaultPassword: '',
        trialTemplate: '',
        templateLanguage: 'pt-BR',
        billMembershipClients: false,
        connectionsToDiscount: 0,
        singleReseller: false,
        singleResellerId: '',
        allowRestreamer: false,
        allowBulkMigration: false,
        allowMultiServer: false,
        maxClientConnections: 0,
        maxServerClients: 0,
      })

      e.bindBody(body)
    } catch (_) {
      return e.json(400, {
        success: false,
        code: 'INVALID_CONFIGURATION',
      })
    }

    try {
      const registration = require(__hooks + '/xui_registration.js')
      const result = registration.registerPanel(e.app, body)
      return e.json(201, result)
    } catch (error) {
      const allowed = [
        'INVALID_CONFIGURATION',
        'INVALID_ENDPOINT',
        'INVALID_DNS',
        'INVALID_GROUP',
        'GROUP_NOT_CONFIRMED',
        'CONNECTION_NOT_VERIFIED',
        'PROXY_NOT_IMPLEMENTED',
        'DUPLICATE_PANEL',
      ]

      const message = String(error)
      const code =
        allowed.find((item) => message === item || message === 'Error: ' + item) ||
        'PANEL_CREATE_FAILED'

      return e.json(400, {
        success: false,
        code: code,
      })
    }
  },
  $apis.bodyLimit(65536),
)
