// Gestor XUI - Trial execution state controller.
// No network operations are performed by this module.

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

function ownedRecord(app, auth, requestId) {

  if (
    typeof requestId !== 'string' ||
    !/^[a-zA-Z0-9_-]{1,64}$/.test(requestId)
  ) {
    fail('INVALID_REQUEST_ID')
  }

  const record = app.findRecordById(
    'xui_trial_requests',
    requestId
  )

  if (
    record.getString('owner') !== auth.id
  ) {
    fail('ACCESS_DENIED')
  }

  return record

}

function validateSnapshot(app, record) {

  const plan = app.findRecordById(
    'xui_plans',
    record.getString('plan')
  )

  const panel = app.findRecordById(
    'xui_panels',
    record.getString('panel')
  )

  const configuration =
    app.findFirstRecordByData(
      'xui_panel_configuration',
      'panel',
      panel.id
    )

  let snapshot

  try {

    const raw = record.getString('plan_snapshot')

    if (
      typeof raw !== 'string' ||
      !raw ||
      raw.length > 131072
    ) {
      fail('INVALID_PLAN_SNAPSHOT')
    }

    snapshot = JSON.parse(raw)

  } catch (_) {

    fail('INVALID_PLAN_SNAPSHOT')

  }

  if (
    !snapshot ||
    typeof snapshot !== 'object' ||
    Array.isArray(snapshot)
  ) {

    fail('INVALID_PLAN_SNAPSHOT')

  }

  if (
    !snapshot ||
    snapshot.version !== 1 ||
    plan.getString('owner') !==
      record.getString('owner') ||
    plan.getString('panel') !== panel.id ||
    plan.getString('status') !== 'active' ||
    !plan.getBool('is_test') ||
    !plan.getBool('show_quick_test') ||
    configuration.getString('visibility') !==
      'active' ||
    snapshot.packageId !==
      plan.getString('remote_package_id') ||
    snapshot.packageId !==
      record.getString('remote_package_id') ||
    snapshot.planUpdated !==
      plan.getString('updated') ||
    snapshot.panelUpdated !==
      panel.getString('updated') ||
    snapshot.configurationUpdated !==
      configuration.getString('updated')
  ) {

    fail('TRIAL_CONFIGURATION_CHANGED')

  }

}

function claim(
  app,
  auth,
  adminId,
  requestId
) {

  authorize(auth, adminId)

  let result

  app.runInTransaction((tx) => {

    const record = ownedRecord(
      tx,
      auth,
      requestId
    )

    if (
      record.getString('status') !== 'pending'
    ) {

      fail('TRIAL_ALREADY_DISPATCHED')

    }

    validateSnapshot(tx, record)

    const crypto = require(
      __hooks + '/xui_trial_crypto.js'
    )

    const credentials =
      crypto.decryptTrialCredentials(

        record.getString(
          'credentials_ciphertext'
        ),

        {
          ownerId: auth.id,
          panelId: record.getString('panel'),
          planId: record.getString('plan'),
          requestId: record.id
        }

      )

    if (
      credentials.username !==
        record.getString('generated_username')
    ) {

      fail('TRIAL_USERNAME_MISMATCH')

    }

    const started =
      Math.floor(Date.now() / 1000)

    const expiry = started +
      record.getInt('duration_seconds')

    record.set('status', 'sending')

    record.set(
      'started_at',
      new Date(started * 1000).toISOString()
    )

    record.set(
      'expected_expiry',
      expiry
    )

    tx.save(record)

    // Internal result only.
    // Never return this object directly to the browser.

    result = {

      requestId: record.id,

      panelId: record.getString('panel'),

      planId: record.getString('plan'),

      packageId: record.getString(
        'remote_package_id'
      ),

      username: credentials.username,

      password: credentials.password,

      durationSeconds: record.getInt(
        'duration_seconds'
      ),

      connections: record.getInt(
        'connections'
      ),

      startedAt: started,

      expectedExpiry: expiry

    }

  })

  return result

}

function markUncertain(
  app,
  auth,
  adminId,
  requestId,
  remoteLineId
) {

  authorize(auth, adminId)

  app.runInTransaction((tx) => {

    const record = ownedRecord(
      tx,
      auth,
      requestId
    )

    const status = record.getString('status')

    if (
      status !== 'sending' &&
      status !== 'uncertain'
    ) {

      fail('INVALID_TRIAL_STATE')

    }

    if (remoteLineId) {

      if (
        typeof remoteLineId !== 'string' ||
        !/^[1-9][0-9]{0,9}$/.test(
          remoteLineId
        )
      ) {

        fail('INVALID_REMOTE_LINE_ID')

      }

      const existing = record.getString(
        'remote_line_id'
      )

      if (existing && existing !== remoteLineId) {

        fail('REMOTE_LINE_ID_CONFLICT')

      }

      record.set(
        'remote_line_id',
        remoteLineId
      )

    }

    record.set('status', 'uncertain')

    record.set(
      'error_code',
      'TRIAL_RECONCILIATION_REQUIRED'
    )

    tx.save(record)

  })

}

function rejectBeforeDispatch(
  app,
  auth,
  adminId,
  requestId
) {

  authorize(auth, adminId)

  app.runInTransaction((tx) => {

    const record = ownedRecord(
      tx,
      auth,
      requestId
    )

    if (
      record.getString('status') !== 'pending'
    ) {

      fail('TRIAL_ALREADY_DISPATCHED')

    }

    record.set('status', 'rejected')

    record.set(
      'error_code',
      'TRIAL_PRECONDITION_FAILED'
    )

    tx.save(record)

  })

}

module.exports = {

  claim,

  markUncertain,

  rejectBeforeDispatch

}
