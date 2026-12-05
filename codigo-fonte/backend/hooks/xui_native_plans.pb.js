routerAdd(
  'POST',
  '/backend/v1/xui/plans',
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

    const adminId = '!SEM_AUTORIZACAO_DE_ORIGEM!'

    if (
      e.auth.collection().name !== 'users' ||
      e.auth.id !== adminId
    ) {

      return e.json(403, {

        success: false,

        code: 'ACCESS_DENIED'

      })

    }

    const body = new DynamicModel({

      action: '',

      planId: '',

      panelId: '',

      name: '',

      remotePackageId: '',

      status: '',

      sortOrder: 0,

      isTest: false,

      showQuickTest: false,

      adultContent: false,

      price: -1,

      hasCustomPrice: false,

      myPrice: 0,

      credits: -1,

      connections: 0,

      durationValue: 0,

      durationUnit: '',

      templateText: '',

      limit: 50,

      offset: 0

    })

    try {

      e.bindBody(body)

    } catch (_) {

      return e.json(400, {

        success: false,

        code: 'INVALID_REQUEST'

      })

    }

    const engine = require(
      __hooks + '/xui_native_plans.js'
    )

    try {

      if (body.action === 'list') {

        const records =
          engine.listPlans(

            e.app,

            e.auth,

            adminId,

            body.limit,

            body.offset

          )

        return e.json(200, {

          success: true,

          code: 'XUI_PLANS_OK',

          records,

          count: records.length

        })

      }

      if (body.action === 'save') {

        const input = {

          planId: body.planId,

          panelId: body.panelId,

          name: body.name,

          remotePackageId:
            body.remotePackageId,

          status: body.status,

          sortOrder: body.sortOrder,

          isTest: body.isTest,

          showQuickTest:
            body.showQuickTest,

          adultContent:
            body.adultContent,

          price: body.price,

          hasCustomPrice:
            body.hasCustomPrice,

          myPrice: body.myPrice,

          credits: body.credits,

          connections: body.connections,

          durationValue:
            body.durationValue,

          durationUnit:
            body.durationUnit,

          templateText:
            body.templateText

        }

        const plan =
          engine.savePlan(

            e.app,

            e.auth,

            adminId,

            input

          )

        return e.json(200, {

          success: true,

          code: 'XUI_PLAN_SAVED',

          plan

        })

      }

      if (body.action === 'deactivate') {

        const plan =
          engine.deactivatePlan(

            e.app,

            e.auth,

            adminId,

            body.planId

          )

        return e.json(200, {

          success: true,

          code: 'XUI_PLAN_DEACTIVATED',

          plan

        })

      }

      return e.json(400, {

        success: false,

        code: 'OPERATION_NOT_ALLOWED'

      })

    } catch (error) {

      const allowed = [

        'INVALID_REQUEST',

        'INVALID_TEXT',

        'INVALID_INTEGER',

        'INVALID_PRICE',

        'INVALID_PRICE_PRECISION',

        'INVALID_BOOLEAN',

        'INVALID_PACKAGE_ID',

        'INVALID_PANEL_ID',

        'INVALID_PLAN_STATUS',

        'INVALID_DURATION_UNIT',

        'INVALID_PLAN_ID',

        'QUICK_TEST_REQUIRES_TRIAL',

        'PACKAGE_NOT_FOUND',

        'PLAN_NOT_FOUND',

        'PLAN_PANEL_IMMUTABLE',

        'PACKAGE_ADULT_LABEL_CONFLICT',

        'PACKAGE_CONNECTION_LIMIT',

        'PANEL_INACTIVE',

        'PANEL_CHANGED_DURING_VALIDATION',

        'INCOMPLETE_REMOTE_BOUQUETS',

        'XUI_CATALOGUE_UNAVAILABLE',

        'INVALID_CREDENTIAL_REFERENCE',

        'ACCESS_DENIED'

      ]

      const message =
        String(error.message || '')

      const code =
        allowed.includes(message)

          ? message

          : 'XUI_PLAN_OPERATION_FAILED'

      const status =

        code === 'ACCESS_DENIED'
          ? 403

          : code === 'XUI_PLAN_OPERATION_FAILED'
            ? 500

            : code === 'XUI_CATALOGUE_UNAVAILABLE'
              ? 503

              : 400

      return e.json(status, {

        success: false,

        code

      })

    }

  },

  $apis.bodyLimit(65536)

)
