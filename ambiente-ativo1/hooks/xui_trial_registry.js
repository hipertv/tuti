// Gestor XUI - Persistent trial request registry.

function fail(code) {
  throw new Error(code)
}

function validId(value) {
  return typeof value === 'string' &&
    /^[A-Za-z0-9_-]{1,64}$/.test(value)
}

function requireOwner(auth, administratorId) {

  if (
    !auth ||
    auth.collection().name !== 'users' ||
    auth.id !== administratorId
  ) {
    fail('ACCESS_DENIED')
  }

}

function findRequest(app, ownerId, requestKey) {

  const records = app.findRecordsByFilter(
    'xui_trial_requests',
    'owner = {:owner} && request_key = {:key}',
    '',
    1,
    0,
    {
      owner: ownerId,
      key: requestKey
    }
  )

  return records.length ? records[0] : null

}

function binding(record) {

  return {
    ownerId: record.getString('owner'),
    panelId: record.getString('panel'),
    planId: record.getString('plan'),
    requestId: record.id
  }

}

function publicRequest(record) {

  return {
    id: record.id,
    planId: record.getString('plan'),
    panelId: record.getString('panel'),
    status: record.getString('status'),
    remoteLineId: record.getString('remote_line_id'),
    durationSeconds: record.getInt('duration_seconds'),
    connections: record.getInt('connections'),
    confirmedExpiry: record.getInt('confirmed_expiry'),
    errorCode: record.getString('error_code')
  }

}

function reserve(
  app,
  auth,
  administratorId,
  input
) {

  requireOwner(auth, administratorId)

  if (
    !input ||
    !validId(input.planId) ||
    typeof input.requestKey !== 'string' ||
    !/^[A-Za-z0-9_-]{16,64}$/.test(
      input.requestKey
    )
  ) {
    fail('INVALID_TRIAL_REQUEST')
  }

  const crypto = require(
    __hooks + '/xui_trial_crypto.js'
  )

  let result

  app.runInTransaction((tx) => {

    const existing = findRequest(
      tx,
      auth.id,
      input.requestKey
    )

    if (existing) {

      if (
        existing.getString('plan') !== input.planId
      ) {
        fail('REQUEST_KEY_CONFLICT')
      }

      result = {
        reused: true,
        request: publicRequest(existing)
      }

      return

    }

    const plan = tx.findRecordById(
      'xui_plans',
      input.planId
    )

    if (
      plan.getString('owner') !== auth.id ||
      plan.getString('status') !== 'active' ||
      !plan.getBool('is_test') ||
      !plan.getBool('show_quick_test')
    ) {
      fail('TRIAL_PLAN_NOT_AVAILABLE')
    }

    const panelId = plan.getString('panel')

    const panel = tx.findRecordById(
      'xui_panels',
      panelId
    )

    const config = tx.findFirstRecordByData(
      'xui_panel_configuration',
      'panel',
      panel.id
    )

    if (
      config.getString('visibility') !== 'active'
    ) {
      fail('PANEL_INACTIVE')
    }

    const pending = tx.findRecordsByFilter(
      'xui_trial_requests',
      "owner = {:owner} && plan = {:plan} && " +
      "(status = 'pending' || status = 'sending' || " +
      "status = 'uncertain')",
      '',
      1,
      0,
      {
        owner: auth.id,
        plan: plan.id
      }
    )

    if (pending.length) {
      fail('TRIAL_REQUEST_ALREADY_PENDING')
    }

    const units = {
      minutes: 60,
      hours: 3600,
      days: 86400
    }

    const duration =
      plan.getInt('duration_value') *
      units[plan.getString('duration_unit')]

    const connections = plan.getInt(
      'connections'
    )

    if (
      !Number.isInteger(duration) ||
      duration < 60 ||
      duration > 604800 ||
      connections < 1 ||
      connections > 1000
    ) {
      fail('INVALID_TRIAL_CONFIGURATION')
    }

    const collection =
      tx.findCollectionByNameOrId(
        'xui_trial_requests'
      )

    const record = new Record(collection)

    record.set('owner', auth.id)
    record.set('panel', panelId)
    record.set('plan', plan.id)
    record.set('request_key', input.requestKey)
    record.set('status', 'pending')

    record.set(
      'remote_package_id',
      plan.getString('remote_package_id')
    )

    record.set('duration_seconds', duration)
    record.set('connections', connections)

    record.set(
      'adult_content',
      plan.getBool('adult_content')
    )

    const username =
      'g' + $security.randomString(20)

    const password =
      $security.randomString(24)

    record.set(
      'generated_username',
      username
    )

    record.set('plan_snapshot', {

      version: 1,

      planName: plan.getString('name'),

      packageId: plan.getString(
        'remote_package_id'
      ),

      panelUpdated: panel.getString(
        'updated'
      ),

      planUpdated: plan.getString(
        'updated'
      ),

      configurationUpdated: config.getString(
        'updated'
      )

    })

    tx.save(record)

    const encrypted =
      crypto.encryptTrialCredentials(
        binding(record),
        {
          username,
          password
        }
      )

    record.set(
      'credentials_ciphertext',
      encrypted
    )

    tx.save(record)

    result = {
      reused: false,
      request: publicRequest(record)
    }

  })

  return result

}

function getOwnedRequest(
  app,
  auth,
  administratorId,
  requestId
) {

  requireOwner(auth, administratorId)

  if (!validId(requestId)) {
    fail('INVALID_TRIAL_REQUEST')
  }

  const record = app.findRecordById(
    'xui_trial_requests',
    requestId
  )

  if (
    record.getString('owner') !== auth.id
  ) {
    fail('TRIAL_REQUEST_NOT_FOUND')
  }

  return publicRequest(record)

}

module.exports = {

  reserve,

  getOwnedRequest

}
