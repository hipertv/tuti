/*
 * Native XUI commercial plans.
 *
 * Remote packages are read-only.
 * Adult content is a local commercial label.
 * Bouquet IDs cannot be supplied by the frontend.
 * Execution remains blocked pending validation.
 */

function fail(code) {

  throw new Error(code)

}

function validId(value) {

  return (
    typeof value === 'string' &&
    /^[A-Za-z0-9_-]{1,64}$/.test(value)
  )

}

function textValue(value, max, required) {

  if (typeof value !== 'string') {

    fail('INVALID_TEXT')

  }

  const result = value.trim()

  if (
    result.length > max ||
    (required && !result.length)
  ) {

    fail('INVALID_TEXT')

  }

  return result

}

function integerValue(value, min, max) {

  if (
    typeof value !== 'number' ||
    !Number.isSafeInteger(value) ||
    value < min ||
    value > max
  ) {

    fail('INVALID_INTEGER')

  }

  return value

}

function moneyValue(value) {

  if (
    typeof value !== 'number' ||
    !Number.isFinite(value) ||
    value < 0 ||
    value > 1000000
  ) {

    fail('INVALID_PRICE')

  }

  const rounded = Math.round(value * 100)

  if (
    Math.abs(value * 100 - rounded) > 0.000001
  ) {

    fail('INVALID_PRICE_PRECISION')

  }

  return rounded / 100

}

function boolValue(value) {

  if (typeof value !== 'boolean') {

    fail('INVALID_BOOLEAN')

  }

  return value

}

function packageId(value) {

  if (
    typeof value !== 'string' ||
    !/^[1-9][0-9]{0,9}$/.test(value) ||
    Number(value) > 2147483647
  ) {

    fail('INVALID_PACKAGE_ID')

  }

  return value

}

function validateInput(input) {

  if (
    !input ||
    typeof input !== 'object' ||
    Array.isArray(input)
  ) {

    fail('INVALID_REQUEST')

  }

  if (!validId(input.panelId)) {

    fail('INVALID_PANEL_ID')

  }

  if (
    input.status !== 'active' &&
    input.status !== 'inactive'
  ) {

    fail('INVALID_PLAN_STATUS')

  }

  const units = [

    'minutes',

    'hours',

    'days',

    'months',

    'years'

  ]

  if (!units.includes(input.durationUnit)) {

    fail('INVALID_DURATION_UNIT')

  }

  const isTest = boolValue(input.isTest)

  const quick = boolValue(
    input.showQuickTest
  )

  const customPrice = boolValue(
    input.hasCustomPrice
  )

  const price = moneyValue(input.price)

  if (quick && !isTest) {

    fail('QUICK_TEST_REQUIRES_TRIAL')

  }

  if (input.planId && !validId(input.planId)) {

    fail('INVALID_PLAN_ID')

  }

  return {

    planId: input.planId || '',

    panelId: input.panelId,

    name: textValue(
      input.name,
      150,
      true
    ),

    remotePackageId: packageId(
      input.remotePackageId
    ),

    status: input.status,

    sortOrder: integerValue(
      input.sortOrder,
      -1000000,
      1000000
    ),

    isTest,

    showQuickTest: quick,

    adultContent: boolValue(
      input.adultContent
    ),

    price,

    hasCustomPrice: customPrice,

    myPrice: customPrice
      ? moneyValue(input.myPrice)
      : 0,

    credits: integerValue(
      input.credits,
      0,
      1000000
    ),

    connections: integerValue(
      input.connections,
      1,
      1000
    ),

    durationValue: integerValue(
      input.durationValue,
      1,
      1000000
    ),

    durationUnit: input.durationUnit,

    templateText: textValue(
      input.templateText,
      20000,
      false
    )

  }

}

function resolvePackage(
  records,
  selectedId
) {

  if (!Array.isArray(records)) {

    fail('INVALID_CATALOGUE')

  }

  const id = packageId(selectedId)

  const matches = records.filter(
    row => row && row.id === id
  )

  if (matches.length !== 1) {

    fail('PACKAGE_NOT_FOUND')

  }

  const remote = matches[0]

  return {

    id,

    name: textValue(
      remote.name,
      255,
      true
    ),

    isTrial: remote.isTrial ?? null,

    officialCredits:
      remote.officialCredits ?? null,

    officialDuration:
      remote.officialDuration ?? null,

    officialDurationUnit:
      remote.officialDurationUnit ?? null,

    trialCredits:
      remote.trialCredits ?? null,

    trialDuration:
      remote.trialDuration ?? null,

    trialDurationUnit:
      remote.trialDurationUnit ?? null,

    maxConnections:
      remote.maxConnections ?? null,

    bouquetIds:
      Array.isArray(remote.bouquetIds)
        ? remote.bouquetIds.map(
            id => packageId(id)
          )
        : null

  }

}

function resolveBouquets(
  remotePackage,
  records
) {

  if (!Array.isArray(records)) {

    fail('INVALID_BOUQUET_CATALOGUE')

  }

  if (remotePackage.bouquetIds === null) {

    return null

  }

  const catalogue = new Map()

  for (const row of records) {

    const id = packageId(row.id)

    if (catalogue.has(id)) {

      fail('DUPLICATE_BOUQUET_ID')

    }

    catalogue.set(
      id,
      textValue(row.name, 255, true)
    )

  }

  return remotePackage.bouquetIds.map(
    id => ({

      id,

      name: catalogue.has(id)
        ? catalogue.get(id)
        : null

    })
  )

}

function requireAdministrator(
  auth,
  expectedAdminId
) {

  if (
    !auth ||
    auth.collection().name !== 'users' ||
    auth.id !== expectedAdminId
  ) {

    fail('ACCESS_DENIED')

  }

}

function readRemoteCatalogue(
  app,
  panel,
  operation,
  remotePackageId
) {

  if (
    ![
      'packages',
      'bouquets',
      'package',
      'package_trial'
    ].includes(operation)
  ) {

    fail('OPERATION_NOT_ALLOWED')

  }

  const credentials =
    app.findRecordById(
      'xui_credentials',
      panel.getString('credential_ref')
    )

  if (
    credentials.getString('panel') !== panel.id ||
    credentials.getInt('key_version') !== 1
  ) {

    fail('INVALID_CREDENTIAL_REFERENCE')

  }

  const configuration =
    app.findFirstRecordByData(
      'xui_panel_configuration',
      'panel',
      panel.id
    )

  if (
    configuration.getString('visibility')
    !== 'active'
  ) {

    fail('PANEL_INACTIVE')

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
      credentials.getString('ciphertext'),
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

    operation,

    endpoint: endpoint.endpoint,

    apiKey: decoded.apiKey,

    allowHttp: endpoint.allowHttp

  }

  if (
    operation === 'package' ||
    operation === 'package_trial'
  ) {

    request.packageId = packageId(
      remotePackageId
    )

  }

  const response =
    executor.executeRequest(request)

  if (
    !response ||
    response.success !== true ||
    response.code !== 'XUI_CATALOGUE_OK' ||
    response.connectionVerified !== true ||
    response.operation !== operation ||
    !Array.isArray(response.records) ||
    response.count !== response.records.length ||
    response.count > 2000
  ) {

    fail('XUI_CATALOGUE_UNAVAILABLE')

  }

  return response.records

}

function publicPlan(record) {

  return {

    id: record.id,

    panelId: record.getString('panel'),

    name: record.getString('name'),

    remotePackageId:
      record.getString('remote_package_id'),

    remotePackageName:
      record.getString('remote_package_name'),

    status: record.getString('status'),

    sortOrder: record.getInt('sort_order'),

    isTest: record.getBool('is_test'),

    showQuickTest:
      record.getBool('show_quick_test'),

    adultContent:
      record.getBool('adult_content'),

    price: record.getFloat('price'),

    myPrice: record.getFloat('my_price'),

    hasCustomPrice:
      record.getBool('has_custom_price'),

    credits: record.getInt('credits'),

    connections: record.getInt('connections'),

    durationValue:
      record.getInt('duration_value'),

    durationUnit:
      record.getString('duration_unit'),

    templateText:
      record.getString('template_text'),

    executionStatus:
      record.getString('execution_status'),

    catalogueVerifiedAt:
      record.getString('catalogue_verified_at'),

    created: record.getString('created'),

    updated: record.getString('updated')

  }

}

function listPlans(
  app,
  auth,
  expectedAdminId,
  limit,
  offset
) {

  requireAdministrator(
    auth,
    expectedAdminId
  )

  const records =
    app.findRecordsByFilter(

      'xui_plans',

      'owner = {:owner}',

      'sort_order,created,id',

      integerValue(limit, 1, 100),

      integerValue(offset, 0, 1000000),

      { owner: auth.id }

    )

  return records.map(publicPlan)

}

function getOwnedPlan(
  app,
  ownerId,
  planId
) {

  if (!validId(planId)) {

    fail('INVALID_PLAN_ID')

  }

  const record =
    app.findRecordById(
      'xui_plans',
      planId
    )

  if (
    record.getString('owner') !== ownerId
  ) {

    fail('PLAN_NOT_FOUND')

  }

  return record

}

function savePlan(
  app,
  auth,
  expectedAdminId,
  input
) {

  requireAdministrator(
    auth,
    expectedAdminId
  )

  const clean = validateInput(input)

  if (clean.planId) {

    const existing =
      getOwnedPlan(
        app,
        auth.id,
        clean.planId
      )

    if (
      existing.getString('panel')
      !== clean.panelId
    ) {

      fail('PLAN_PANEL_IMMUTABLE')

    }

  }

  const panel =
    app.findRecordById(
      'xui_panels',
      clean.panelId
    )

  const packages = readRemoteCatalogue(
    app,
    panel,
    'packages'
  )

  let remotePackage = resolvePackage(
    packages,
    clean.remotePackageId
  )

  if (remotePackage.bouquetIds === null) {

    const details = readRemoteCatalogue(
      app,
      panel,
      'package',
      clean.remotePackageId
    )

    remotePackage = resolvePackage(
      details,
      clean.remotePackageId
    )

  }

  if (
    remotePackage.maxConnections !== null &&
    remotePackage.maxConnections > 0 &&
    clean.connections >
      remotePackage.maxConnections
  ) {

    fail('PACKAGE_CONNECTION_LIMIT')

  }

  const bouquetCatalogue =
    readRemoteCatalogue(
      app,
      panel,
      'bouquets'
    )

  const remoteBouquets =
    resolveBouquets(
      remotePackage,
      bouquetCatalogue
    )

  if (

    remoteBouquets === null ||

    remoteBouquets.some(
      bouquet => bouquet.name === null
    )

  ) {

    fail('INCOMPLETE_REMOTE_BOUQUETS')

  }

  const verifiedAt =
    new Date().toISOString()

  let saved

  app.runInTransaction((tx) => {

    const currentPanel =
      tx.findRecordById(
        'xui_panels',
        clean.panelId
      )

    if (

      currentPanel.getString('base_url')
        !== panel.getString('base_url') ||

      currentPanel.getString('credential_ref')
        !== panel.getString('credential_ref') ||

      currentPanel.getString('updated')
        !== panel.getString('updated')

    ) {

      fail('PANEL_CHANGED_DURING_VALIDATION')

    }

    const config =
      tx.findFirstRecordByData(
        'xui_panel_configuration',
        'panel',
        currentPanel.id
      )

    if (
      config.getString('visibility')
      !== 'active'
    ) {

      fail('PANEL_INACTIVE')

    }

    /*
     * Conflicting adult labels for the same
     * remote package are not allowed.
     */

    const related =
      tx.findRecordsByFilter(

        'xui_plans',

        'owner = {:owner} && ' +
        'panel = {:panel} && ' +
        'remote_package_id = {:packageId} && ' +
        'adult_content != {:adult}',

        '',

        2,

        0,

        {

          owner: auth.id,

          panel: clean.panelId,

          packageId: clean.remotePackageId,

          adult: clean.adultContent

        }

      )

    if (
      related.some(
        record => record.id !== clean.planId
      )
    ) {

      fail('PACKAGE_ADULT_LABEL_CONFLICT')

    }

    let record

    if (clean.planId) {

      record = getOwnedPlan(
        tx,
        auth.id,
        clean.planId
      )

      if (
        record.getString('panel')
        !== clean.panelId
      ) {

        fail('PLAN_PANEL_IMMUTABLE')

      }

    } else {

      record = new Record(

        tx.findCollectionByNameOrId(
          'xui_plans'
        )

      )

      record.set('owner', auth.id)

      record.set('panel', clean.panelId)

    }

    const values = {

      name: clean.name,

      remote_package_id:
        clean.remotePackageId,

      remote_package_name:
        remotePackage.name,

      remote_bouquets_json:
        remoteBouquets,

      remote_package_json:
        remotePackage,

      sort_order: clean.sortOrder,

      status: clean.status,

      is_test: clean.isTest,

      show_quick_test:
        clean.showQuickTest,

      adult_content:
        clean.adultContent,

      price: clean.price,

      my_price: clean.myPrice,

      has_custom_price:
        clean.hasCustomPrice,

      credits: clean.credits,

      connections: clean.connections,

      duration_value:
        clean.durationValue,

      duration_unit:
        clean.durationUnit,

      template_text:
        clean.templateText,

      catalogue_verified_at:
        verifiedAt,

      execution_status:
        'pending'

    }

    for (
      const key of Object.keys(values)
    ) {

      record.set(key, values[key])

    }

    tx.save(record)

    saved = publicPlan(record)

  })

  return saved

}

function deactivatePlan(
  app,
  auth,
  expectedAdminId,
  planId
) {

  requireAdministrator(
    auth,
    expectedAdminId
  )

  let saved

  app.runInTransaction((tx) => {

    const record =
      getOwnedPlan(
        tx,
        auth.id,
        planId
      )

    record.set(
      'status',
      'inactive'
    )

    record.set(
      'show_quick_test',
      false
    )

    record.set(
      'execution_status',
      'blocked'
    )

    tx.save(record)

    saved = publicPlan(record)

  })

  return saved

}

module.exports = {

  validateInput,

  resolvePackage,

  resolveBouquets,

  requireAdministrator,

  listPlans,

  savePlan,

  deactivatePlan,

  publicPlan

}
