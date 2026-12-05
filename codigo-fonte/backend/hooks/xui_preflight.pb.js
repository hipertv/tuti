routerAdd(
  'POST',
  '/backend/v1/xui/panels/preflight',
  (e) => {

    e.response.header().set(
      'Cache-Control',
      'no-store'
    )

    if (!e.auth) {

      return e.json(401, {
        success: false,
        code: 'AUTHENTICATION_REQUIRED',
        connectionVerified: false
      })

    }

    if (
      e.auth.collection().name !== 'users' ||
      e.auth.id !== '!SEM_AUTORIZACAO_DE_ORIGEM!'
    ) {

      return e.json(403, {
        success: false,
        code: 'ACCESS_DENIED',
        connectionVerified: false
      })

    }

    const body = new DynamicModel({
      endpoint: '',
      apiKey: '',
      allowHttp: false
    })

    try {

      e.bindBody(body)

      body.endpoint = body.endpoint.trim()
      body.apiKey = body.apiKey.trim()

      if (
        !body.endpoint ||
        body.endpoint.length > 500 ||
        !body.apiKey ||
        body.apiKey.length > 512
      ) {

        return e.json(400, {
          success: false,
          code: 'INVALID_REQUEST',
          connectionVerified: false
        })

      }

    } catch (_) {

      return e.json(400, {
        success: false,
        code: 'INVALID_REQUEST',
        connectionVerified: false
      })

    }

    try {

      const executor = require(
        __hooks + '/xui_preflight_executor.js'
      )

      const result = executor.executeRequest({

        endpoint: body.endpoint,

        apiKey: body.apiKey,

        allowHttp: body.allowHttp === true

      })

      const allowedErrors = [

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

      if (result.success !== true) {

        const code = allowedErrors.includes(
          result.code
        )
          ? result.code
          : 'CONNECTION_FAILED'

        return e.json(200, {

          success: false,

          connectionVerified: false,

          code: code

        })

      }

      if (
        result.code !== 'XUI_HANDSHAKE_OK' ||
        result.connectionVerified !== true ||
        !['http', 'https'].includes(result.protocol) ||
        !Number.isSafeInteger(result.groupsCount) ||
        result.groupsCount < 1 ||
        result.groupsCount > 500 ||
        !Array.isArray(result.groups) ||
        result.groups.length !== result.groupsCount ||
        !result.groups.every(group =>
          group &&
          typeof group.id === 'string' &&
          /^[1-9][0-9]{0,18}$/.test(group.id) &&
          typeof group.name === 'string' &&
          group.name.trim().length > 0 &&
          group.name.length <= 255
        )
      ) {

        return e.json(502, {

          success: false,

          connectionVerified: false,

          code: 'INVALID_EXECUTOR_RESPONSE'

        })

      }

      return e.json(200, {

        success: true,

        code: 'XUI_HANDSHAKE_OK',

        connectionVerified: true,

        protocol: result.protocol,

        encryptedTransport:
          result.protocol === 'https',

        groupsCount: result.groupsCount,
        groups: result.groups.map(group => ({
          id: group.id,
          name: group.name
        }))

      })

    } catch (_) {

      return e.json(500, {

        success: false,

        connectionVerified: false,

        code: 'XUI_EXECUTION_ERROR'

      })

    }

  },
  $apis.bodyLimit(8192)
)
