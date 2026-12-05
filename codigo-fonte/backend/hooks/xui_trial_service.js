// Gestor XUI - Central trial service.
// Native XUI only. No Sigma transport.

function fail(code) {
  throw new Error(code)
}

function authorize(auth, adminId) {

  if (
    !auth ||
    auth.collection().name !== 'users' ||
    auth.id !== adminId
  ) {
    fail('ACCESS_DENIED')
  }

}

function loadContext(app, auth, planId) {

  if (
    typeof planId !== 'string' ||
    !/^[A-Za-z0-9_-]{1,64}$/.test(planId)
  ) {
    fail('INVALID_PLAN_ID')
  }

  const plan = app.findRecordById(
    'xui_plans',
    planId
  )

  if (
    plan.getString('owner') !== auth.id ||
    plan.getString('status') !== 'active' ||
    !plan.getBool('is_test') ||
    !plan.getBool('show_quick_test')
  ) {
    fail('TRIAL_PLAN_NOT_AVAILABLE')
  }

  const panel = app.findRecordById(
    'xui_panels',
    plan.getString('panel')
  )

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

  const credential = app.findRecordById(
    'xui_credentials',
    panel.getString('credential_ref')
  )

  if (
    credential.getString('panel') !== panel.id ||
    credential.getInt('key_version') !== 1
  ) {
    fail('INVALID_CREDENTIAL_REFERENCE')
  }

  const crypto = require(
    __hooks + '/xui_crypto.js'
  )

  const secret = crypto.decryptCredentials(
    credential.getString('ciphertext'),
    panel.id
  )

  const origin = panel
    .getString('base_url')
    .replace(/\/+$/, '')

  if (
    !/^https?:\/\/[^/?#]+$/.test(origin) ||
    !/^[A-Za-z0-9_-]{1,255}$/.test(
      secret.accessCode
    )
  ) {
    fail('INVALID_STORED_ENDPOINT')
  }

  const units = {
    minutes: 60,
    hours: 3600,
    days: 86400
  }

  const seconds =
    plan.getInt('duration_value') *
    units[plan.getString('duration_unit')]

  const connections = plan.getInt(
    'connections'
  )

  const packageId = plan.getString(
    'remote_package_id'
  )

  if (
    !Number.isInteger(seconds) ||
    seconds < 60 ||
    seconds > 604800 ||
    !Number.isInteger(connections) ||
    connections < 1 ||
    connections > 1000 ||
    !/^[1-9][0-9]{0,9}$/.test(packageId)
  ) {
    fail('INVALID_TRIAL_CONFIGURATION')
  }

  return {
    panelId: panel.id,
    planId: plan.id,
    packageId,
    durationSeconds: seconds,
    connections,
    endpoint:
      origin + '/' + secret.accessCode + '/',
    apiKey: secret.apiKey,
    allowHttp: origin.startsWith('http://'),

    revision: JSON.stringify([
      plan.getString('updated'),
      panel.getString('updated'),
      configuration.getString('updated'),
      credential.id,
      credential.getString('updated')
    ])
  }

}

function transportContext(context) {

  return {
    endpoint: context.endpoint,
    apiKey: context.apiKey,
    allowHttp: context.allowHttp
  }

}

function assess(app, auth, adminId, planId) {

  authorize(auth, adminId)

  const context = loadContext(
    app,
    auth,
    planId
  )

  const executor = require(
    __hooks + '/xui_trial_executor.js'
  )

  const response = executor.executeRequest({

    operation: 'trial_capabilities',

    ...transportContext(context),

    packageId: context.packageId,

    durationSeconds: context.durationSeconds,

    connections: context.connections

  })

  if (
    !response ||
    response.success !== true ||
    response.connectionVerified !== true ||
    response.code !== 'TRIAL_CAPABILITIES_READ'
  ) {

    fail('TRIAL_CAPABILITY_UNAVAILABLE')

  }

  const account = response.account || {}

  const pack = response.package || {}

  const compatible =
    account.accountReadVerified === true &&
    account.trialPermissionHint !== false &&
    account.linePermissionHint !== false &&
    pack.packageReadVerified === true &&
    pack.packageId === context.packageId &&
    pack.requestedDurationSeconds ===
      context.durationSeconds &&
    pack.requestedConnections ===
      context.connections &&
    pack.freeTrialConfirmed === true &&
    pack.standardTrialCandidate === true

  return {
    compatible,
    planId: context.planId,
    durationSeconds: context.durationSeconds,
    connections: context.connections,

    blockingReasons:
      Array.isArray(pack.blockingReasons)
        ? pack.blockingReasons.filter(reason =>
            [
              'PACKAGE_TRIAL_NOT_CONFIRMED',
              'PACKAGE_DURATION_MISMATCH',
              'PACKAGE_CONNECTIONS_MISMATCH',
              'PACKAGE_COST_NOT_CONFIRMED'
            ].includes(reason)
          )
        : [],

    creationVerified: false
  }

}

function executeReserved(
  app,
  auth,
  adminId,
  requestId
) {

  authorize(auth, adminId)

  const registry = require(
    __hooks + '/xui_trial_registry.js'
  )

  const execution = require(
    __hooks + '/xui_trial_execution.js'
  )

  const executor = require(
    __hooks + '/xui_trial_executor.js'
  )

  const reserved = registry.getOwnedRequest(
    app,
    auth,
    adminId,
    requestId
  )

  if (reserved.status !== 'pending') {

    fail('TRIAL_ALREADY_DISPATCHED')

  }

  const initial = loadContext(
    app,
    auth,
    reserved.planId
  )

  const capability = assess(
    app,
    auth,
    adminId,
    reserved.planId
  )

  if (!capability.compatible) {

    execution.rejectBeforeDispatch(
      app,
      auth,
      adminId,
      requestId
    )

    return {
      success: false,
      code: 'TRIAL_PACKAGE_INCOMPATIBLE',
      blockingReasons:
        capability.blockingReasons
    }

  }

  const context = loadContext(
    app,
    auth,
    reserved.planId
  )

  if (
    initial.revision !== context.revision ||
    reserved.panelId !== context.panelId
  ) {

    fail('TRIAL_CONFIGURATION_CHANGED')

  }

  // Persist dispatch state before network I/O.

  const claimed = execution.claim(
    app,
    auth,
    adminId,
    requestId
  )

  if (
    claimed.panelId !== context.panelId ||
    claimed.packageId !== context.packageId ||
    claimed.durationSeconds !==
      context.durationSeconds ||
    claimed.connections !== context.connections
  ) {

    execution.markUncertain(
      app,
      auth,
      adminId,
      requestId,
      ''
    )

    fail('TRIAL_CONFIGURATION_CHANGED')

  }

  let result

  try {

    result = executor.executeRequest({

      operation: 'trial_create',

      ...transportContext(context),

      packageId: claimed.packageId,

      durationSeconds: claimed.durationSeconds,

      connections: claimed.connections,

      username: claimed.username,

      password: claimed.password

    })

  } catch (_) {

    execution.markUncertain(
      app,
      auth,
      adminId,
      requestId,
      ''
    )

    return {
      success: false,
      code: 'TRIAL_RECONCILIATION_REQUIRED',
      requestId
    }

  }

  // A trusted gateway may explicitly confirm that
  // upstream creation was never dispatched.

  if (
    result &&
    result.success === false &&
    result.connectionVerified === true &&
    result.dispatchState === 'not_sent' &&
    !result.remoteLineId &&
    [
      'TRIAL_PACKAGE_INCOMPATIBLE',
      'TRIAL_PERMISSION_DENIED',
      'TRIAL_CREDIT_COST_NOT_VERIFIED'
    ].includes(result.code)
  ) {

    app.runInTransaction((tx) => {

      const record = tx.findRecordById(
        'xui_trial_requests',
        requestId
      )

      if (
        record.getString('owner') !== auth.id ||
        record.getString('status') !== 'sending' ||
        record.getString('remote_line_id')
      ) {

        fail('INVALID_TRIAL_STATE')

      }

      record.set('status', 'rejected')
      record.set('error_code', result.code)

      tx.save(record)

    })

    return {
      success: false,
      code: result.code,
      requestId
    }

  }

  const remoteId =
    result &&
    typeof result.remoteLineId === 'string' &&
    /^[1-9][0-9]{0,9}$/.test(
      result.remoteLineId
    )
      ? result.remoteLineId
      : ''

  // Preserve the remote ID before any further read.
  // Never automatically repeat a remote write.

  execution.markUncertain(
    app,
    auth,
    adminId,
    requestId,
    remoteId
  )

  if (!remoteId) {

    return {
      success: false,
      code: 'TRIAL_RECONCILIATION_REQUIRED',
      requestId
    }

  }

  let confirmed

  try {

    confirmed = executor.executeRequest({

      operation: 'trial_confirm',

      ...transportContext(context),

      remoteLineId: remoteId,

      username: claimed.username,

      password: claimed.password,

      durationSeconds: claimed.durationSeconds,

      connections: claimed.connections,

      startedAt: claimed.startedAt

    })

  } catch (_) {

    return {
      success: false,
      code: 'TRIAL_RECONCILIATION_REQUIRED',
      requestId
    }

  }

  if (
    !confirmed ||
    confirmed.success !== true ||
    confirmed.connectionVerified !== true ||
    confirmed.code !== 'TRIAL_LINE_CONFIRMED' ||
    confirmed.remoteLineId !== remoteId ||
    confirmed.connections !== claimed.connections ||
    !Number.isInteger(confirmed.expiresAt) ||
    confirmed.expiresAt <=
      Math.floor(Date.now() / 1000) ||
    Math.abs(
      confirmed.expiresAt -
      claimed.expectedExpiry
    ) > 120
  ) {

    return {
      success: false,
      code: 'TRIAL_RECONCILIATION_REQUIRED',
      requestId
    }

  }

  // Full remote ownership and package validation
  // must precede the final confirmed transition.
  // Do not report success or expose credentials yet.

  return {
    success: false,
    code: 'TRIAL_FINAL_VERIFICATION_REQUIRED',
    requestId,
    remoteLineId: remoteId,
    expiresAt: confirmed.expiresAt,
    connections: confirmed.connections
  }

}

module.exports = {
  assess,
  executeReserved
}
