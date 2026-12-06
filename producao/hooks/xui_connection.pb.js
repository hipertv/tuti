
routerAdd(
  'POST',
  '/backend/v1/xui/panels/test-connection',
  (e) => {

    e.response.header().set(
      'Cache-Control', 'no-store'
    )

    if (!e.auth) {
      return e.json(401, {
        success: false,
        code: 'AUTHENTICATION_REQUIRED'
      })
    }

    if (
      e.auth.collection().name !== 'users' ||
      e.auth.id !== "u4xy37nvq6o4gpz"
    ) {
      return e.json(403, {
        success: false,
        code: 'ACCESS_DENIED'
      })
    }

    const body = new DynamicModel({
      panelId: ''
    })

    try {

      e.bindBody(body)

      if (
        !/^[A-Za-z0-9_-]{1,64}$/.test(
          body.panelId
        )
      ) {
        throw new Error()
      }

    } catch (_) {

      return e.json(400, {
        success: false,
        code: 'INVALID_PANEL_ID'
      })

    }

    let panel

    try {

      panel = e.app.findRecordById(
        'xui_panels',
        body.panelId
      )

    } catch (_) {

      return e.json(404, {
        success: false,
        code: 'PANEL_NOT_FOUND'
      })

    }

    try {

      const credential =
        e.app.findRecordById(
          'xui_credentials',
          panel.getString('credential_ref')
        )

      if (
        credential.getString('panel') !== panel.id ||
        credential.getInt('key_version') !== 1
      ) {

        return e.json(409, {
          success: false,
          code: 'INVALID_CREDENTIAL_REFERENCE'
        })

      }

      const settings =
        e.app.findFirstRecordByData(
          'xui_panel_configuration',
          'panel',
          panel.id
        )

      const crypto = require(
        __hooks + '/xui_crypto.js'
      )

      const registration = require(
        __hooks + '/xui_registration.js'
      )

      const executor = require(
        __hooks + '/xui_preflight_executor.js'
      )

      const decoded =
        crypto.decryptCredentials(
          credential.getString('ciphertext'),
          panel.id
        )

      const endpoint =
        registration.normalizeEndpoint(

          panel.getString('base_url') +
          '/' + decoded.accessCode + '/'

        )

      const result = executor.executeRequest({

        endpoint: endpoint.endpoint,
        apiKey: decoded.apiKey,
        allowHttp: endpoint.allowHttp

      })

      if (
        result.success !== true ||
        result.connectionVerified !== true ||
        result.code !== 'XUI_HANDSHAKE_OK' ||
        !Array.isArray(result.groups)
      ) {

        const allowed = [
          'INVALID_ENDPOINT',
          'INVALID_ENDPOINT_PATH',
          'INVALID_PROTOCOL',
          'INVALID_HOST',
          'INVALID_API_KEY',
          'INVALID_DESTINATION_IP',
          'INVALID_DESTINATION_POLICY',
          'DESTINATION_NOT_AUTHORIZED',
          'DESTINATION_IP_MISMATCH',
          'HTTP_CONSENT_REQUIRED',
          'ACCESS_CODE_REQUIRED',
          'ACCESS_DENIED',
          'GROUPS_NOT_CONFIRMED',
          'GROUP_LIMIT_EXCEEDED',
          'TLS_CERTIFICATE_INVALID',
          'CONNECTION_TIMEOUT',
          'CONNECTION_FAILED',
          'EXECUTION_TIMEOUT',
          'INVALID_JSON_RESPONSE',
          'UPSTREAM_HTTP_ERROR',
          'REDIRECT_BLOCKED',
          'RATE_LIMITED',
          'API_REJECTED',
          'RESPONSE_TOO_LARGE',
          'INVALID_REQUEST',
          'POLICY_UNAVAILABLE'
        ]
        const code = result.success !== true && allowed.includes(result.code)
          ? result.code : 'CONNECTION_FAILED'
        return e.json(200, {
          success: false,
          verified: false,
          code
        })

      }

      const confirmed = result.groups.some(
        group =>
          group.id === settings.getString('group_id')
      )

      if (!confirmed) {

        return e.json(200, {
          success: false,
          verified: false,
          code: 'GROUP_NOT_CONFIRMED'
        })

      }

      return e.json(200, {
        success: true,
        verified: true,
        code: 'XUI_HANDSHAKE_OK',
        groupsCount: result.groupsCount
      })

    } catch (_) {

      return e.json(500, {
        success: false,
        verified: false,
        code: 'XUI_EXECUTION_ERROR'
      })

    }

  },
  $apis.bodyLimit(4096)
)
