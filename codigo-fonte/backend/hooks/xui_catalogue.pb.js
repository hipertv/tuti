routerAdd(
  'POST',
  '/backend/v1/xui/catalogue',
  (e) => {

    e.response.header().set(
      'Cache-Control',
      'no-store'
    )

    if (!e.auth) {

      return e.json(401, {
        success: false,
        code: 'AUTHENTICATION_REQUIRED'
      })

    }

    if (
      e.auth.collection().name !== 'users' ||
      e.auth.id !== '!SEM_AUTORIZACAO_DE_ORIGEM!'
    ) {

      return e.json(403, {
        success: false,
        code: 'ACCESS_DENIED'
      })

    }

    const body = new DynamicModel({

      panelId: '',

      operation: '',

      packageId: ''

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

      if (
        ![
          'packages',
          'bouquets',
          'package',
          'package_trial'
        ].includes(body.operation)
      ) {

        throw new Error()

      }

      const detail = [
        'package',
        'package_trial'
      ].includes(body.operation)

      if (detail) {

        if (
          !/^[1-9][0-9]{0,9}$/.test(
            body.packageId
          ) ||
          Number(body.packageId) > 2147483647
        ) {

          throw new Error()

        }

      } else if (body.packageId) {

        throw new Error()

      }

    } catch (_) {

      return e.json(400, {
        success: false,
        code: 'INVALID_REQUEST'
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

      const configuration =
        e.app.findFirstRecordByData(
          'xui_panel_configuration',
          'panel',
          panel.id
        )

      if (
        configuration.getString('visibility') !== 'active'
      ) {

        return e.json(409, {
          success: false,
          code: 'PANEL_INACTIVE'
        })

      }

      const crypto = require(
        __hooks + '/xui_crypto.js'
      )

      const registration = require(
        __hooks + '/xui_registration.js'
      )

      const executor = require(
        __hooks + '/xui_catalogue_executor.js'
      )

      const decoded =
        crypto.decryptCredentials(
          credential.getString('ciphertext'),
          panel.id
        )

      const endpoint =
        registration.normalizeEndpoint(

          panel.getString('base_url') +
          '/' +
          decoded.accessCode +
          '/'

        )

      const request = {

        operation: body.operation,

        endpoint: endpoint.endpoint,

        apiKey: decoded.apiKey,

        allowHttp: endpoint.allowHttp

      }

      if (body.packageId) {

        request.packageId = body.packageId

      }

      const result =
        executor.executeRequest(request)

      if (result.success !== true) {

        const safeCode =
          typeof result.code === 'string' &&
          /^[A-Z0-9_]{1,80}$/.test(result.code)
            ? result.code
            : 'CATALOGUE_EXECUTION_FAILED'

        return e.json(200, {
          success: false,
          code: safeCode
        })

      }

      if (
        result.code !== 'XUI_CATALOGUE_OK' ||
        result.connectionVerified !== true ||
        result.operation !== body.operation ||
        !Array.isArray(result.records) ||
        result.count !== result.records.length ||
        result.count > 2000
      ) {

        throw new Error()

      }

      return e.json(200, {

        success: true,

        code: 'XUI_CATALOGUE_OK',

        operation: body.operation,

        count: result.count,

        records: result.records

      })

    } catch (_) {

      return e.json(500, {

        success: false,

        code: 'CATALOGUE_EXECUTION_FAILED'

      })

    }

  },

  $apis.bodyLimit(4096)

)
