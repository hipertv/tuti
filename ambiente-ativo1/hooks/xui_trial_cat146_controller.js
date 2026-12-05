/*
 * Gestor XUI - CAT146 transaction orchestration.
 *
 * Internal module. No public route.
 * Dispatch requires a separately authorized transport.
 */

function fail(code) {
    throw new Error(code)
}

function authorize(auth, administratorId) {

    if (
        !auth ||
        typeof administratorId !== 'string' ||
        !administratorId ||
        auth.collection().name !== 'users' ||
        auth.id !== administratorId
    ) {
        fail('ACCESS_DENIED')
    }
}

function validId(value) {

    return (
        typeof value === 'string' &&
        /^[A-Za-z0-9_-]{1,64}$/.test(value)
    )
}

function remoteId(value) {

    return (
        typeof value === 'string' &&
        /^[1-9][0-9]{0,9}$/.test(value) &&
        Number(value) <= 2147483647
    )
}

function ownedRequest(app, auth, requestId) {

    if (!validId(requestId)) {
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

function readSnapshot(record) {

    const snapshot = JSON.parse(
        record.getString('plan_snapshot')
    )

    if (
        !snapshot ||
        typeof snapshot !== 'object' ||
        Array.isArray(snapshot) ||
        snapshot.version !== 1
    ) {
        fail('INVALID_PLAN_SNAPSHOT')
    }

    return snapshot
}

function loadContext(app, auth, requestId) {

    const record = ownedRequest(
        app,
        auth,
        requestId
    )

    const plan = app.findRecordById(
        'xui_plans',
        record.getString('plan')
    )

    const panel = app.findRecordById(
        'xui_panels',
        record.getString('panel')
    )

    const config = app.findFirstRecordByData(
        'xui_panel_configuration',
        'panel',
        panel.id
    )

    const credential = app.findRecordById(
        'xui_credentials',
        panel.getString('credential_ref')
    )

    const snapshot = readSnapshot(record)

    if (
        plan.getString('owner') !== auth.id ||
        plan.getString('panel') !== panel.id ||
        plan.getString('status') !== 'active' ||
        !plan.getBool('is_test') ||
        !plan.getBool('show_quick_test') ||
        config.getString('visibility') !== 'active' ||
        credential.getString('panel') !== panel.id ||
        credential.getInt('key_version') !== 1 ||
        snapshot.planUpdated !==
            plan.getString('updated') ||
        snapshot.panelUpdated !==
            panel.getString('updated') ||
        snapshot.configurationUpdated !==
            config.getString('updated') ||
        snapshot.packageId !==
            plan.getString('remote_package_id') ||
        snapshot.packageId !==
            record.getString('remote_package_id')
    ) {
        fail('TRIAL_CONFIGURATION_CHANGED')
    }

    const timezone = config.getString('timezone')

    if (
        !/^[A-Za-z0-9_+/-]{1,100}$/.test(timezone)
    ) {
        fail('SERVER_TIMEZONE_REQUIRED')
    }

    const crypto = require(
        __hooks + '/xui_crypto.js'
    )

    const decoded = crypto.decryptCredentials(
        credential.getString('ciphertext'),
        panel.id
    )

    const origin = panel
        .getString('base_url')
        .replace(/\/+$/, '')

    if (
        !/^https?:\/\/[^/?#]+$/.test(origin) ||
        !/^[A-Za-z0-9_-]{1,255}$/.test(
            decoded.accessCode
        )
    ) {
        fail('INVALID_ENDPOINT')
    }

    return {
        endpoint:
            origin + '/' +
            decoded.accessCode + '/',

        apiKey: decoded.apiKey,

        allowHttp:
            origin.startsWith('http://'),

        timezone,

        credentialId: credential.id,

        revision: JSON.stringify([
            plan.getString('updated'),
            panel.getString('updated'),
            config.getString('updated'),
            credential.id,
            credential.getString('updated')
        ])
    }
}

function transport(context) {

    return {
        endpoint: context.endpoint,
        apiKey: context.apiKey,
        allowHttp: context.allowHttp
    }
}

function pendingResult(requestId) {

    return {
        success: false,
        code: 'TRIAL_RECONCILIATION_REQUIRED',
        requestId,
        retryCreation: false
    }
}

function validateConfirmation(
    result,
    lineId,
    snapshot
) {

    if (
        !result ||
        result.success !== true ||
        result.code !== 'TRIAL_CAT146_CONFIRMED' ||
        result.connectionVerified !== true ||
        !remoteId(lineId) ||
        result.remoteLineId !== lineId ||
        result.connections !== snapshot.connections ||
        !Number.isInteger(result.expiresAt) ||
        result.expiresAt <=
            Math.floor(Date.now() / 1000) ||
        Math.abs(
            result.expiresAt -
            snapshot.expectedExpiry
        ) > 120
    ) {
        return false
    }

    return [
        'ownerVerified',
        'packageVerified',
        'bouquetsVerified',
        'outputsVerified'
    ].every(
        field => result[field] === true
    )
}

function finalize(
    app,
    auth,
    administratorId,
    requestId,
    confirmation
) {

    authorize(auth, administratorId)

    let response

    app.runInTransaction((tx) => {

        const record = ownedRequest(
            tx,
            auth,
            requestId
        )

        if (
            record.getString('status') !==
                'uncertain'
        ) {
            fail('INVALID_TRIAL_STATE')
        }

        const stored = readSnapshot(record)

        if (
            !stored.cat146 ||
            !stored.cat146Dispatch
        ) {
            fail('CAT146_DISPATCH_NOT_REGISTERED')
        }

        const lineId = record.getString(
            'remote_line_id'
        )

        if (
            !validateConfirmation(
                confirmation,
                lineId,
                stored.cat146
            )
        ) {
            fail('CAT146_CONFIRMATION_FAILED')
        }

        const duplicates = tx.findRecordsByFilter(
            'xui_trial_requests',
            'panel = {:panel} && remote_line_id = {:line}',
            '',
            2,
            0,
            {
                panel: record.getString('panel'),
                line: lineId
            }
        )

        if (
            duplicates.some(
                item => item.id !== record.id
            )
        ) {
            fail('REMOTE_LINE_ID_CONFLICT')
        }

        record.set('status', 'confirmed')

        record.set(
            'confirmed_expiry',
            confirmation.expiresAt
        )

        record.set(
            'confirmed_at',
            new Date().toISOString()
        )

        record.set('error_code', '')

        tx.save(record)

        const nativeClients = require(
            __hooks + '/xui_native_clients.js'
        )

        const registeredClient =
            nativeClients.registerConfirmedTrial(
                tx,
                record
            )

        if (
            !registeredClient ||
            !registeredClient.id
        ) {
            fail('NATIVE_CLIENT_REGISTRATION_FAILED')
        }

        response = {
            success: true,
            code: 'TRIAL_CAT146_CONFIRMED',
            requestId: record.id,
            clientId: registeredClient.id,
            remoteLineId: lineId,
            expiresAt: confirmation.expiresAt,
            connections: confirmation.connections
        }

    })

    return response
}

function buildAuthorizationBinding(
    context,
    claimed
) {

    if (
        !context ||
        !claimed ||
        typeof context.endpoint !== 'string' ||
        !context.endpoint ||
        typeof context.apiKey !== 'string' ||
        !context.apiKey ||
        typeof claimed.password !== 'string' ||
        !claimed.password
    ) {

        fail('INVALID_AUTHORIZATION_BINDING')
    }

    const binding = {

        version: 1,

        endpointHash:
            $security.sha256(context.endpoint),

        credentialHash:
            $security.sha256(context.apiKey),

        passwordHash:
            $security.sha256(claimed.password)

    }

    validateAuthorizationBinding(binding)

    return binding
}

function validateAuthorizationBinding(binding) {

    if (
        !binding ||
        typeof binding !== 'object' ||
        Array.isArray(binding) ||
        binding.version !== 1 ||
        Object.keys(binding).length !== 4
    ) {

        fail('INVALID_AUTHORIZATION_BINDING')
    }

    for (const field of [
        'endpointHash',
        'credentialHash',
        'passwordHash'
    ]) {

        if (
            typeof binding[field] !== 'string' ||
            !/^[a-f0-9]{64}$/.test(binding[field])
        ) {

            fail('INVALID_AUTHORIZATION_BINDING')
        }

    }

    return true
}


function consumeDispatch(
    app,
    auth,
    administratorId,
    requestId,
    revision,
    binding
) {

    authorize(auth, administratorId)

    let contract

    app.runInTransaction((tx) => {

        const record = ownedRequest(
            tx,
            auth,
            requestId
        )

        if (
            record.getString('status') !== 'sending' ||
            record.getString('remote_line_id')
        ) {
            fail('TRIAL_ALREADY_DISPATCHED')
        }

        const context = loadContext(
            tx,
            auth,
            requestId
        )

        if (context.revision !== revision) {
            fail('TRIAL_CONFIGURATION_CHANGED')
        }

        const stored = readSnapshot(record)

        if (
            !stored.cat146 ||
            stored.cat146Dispatch
        ) {
            fail('CAT146_DISPATCH_BLOCKED')
        }

        if (
            stored.cat146.expectedExpiry !==
                record.getInt('expected_expiry') ||
            stored.cat146.packageId !==
                record.getString('remote_package_id') ||
            stored.cat146.connections !==
                record.getInt('connections')
        ) {
            fail('CAT146_SNAPSHOT_MISMATCH')
        }

        validateAuthorizationBinding(binding)

        if (stored.cat146AuthorizationBinding) {

            fail('AUTHORIZATION_BINDING_ALREADY_EXISTS')

        }

        stored.cat146AuthorizationBinding = binding

        stored.cat146Dispatch = {
            version: 1,
            consumedAt: new Date().toISOString()
        }

        record.set(
            'plan_snapshot',
            stored
        )

        /*
         * Persist uncertain BEFORE calling the remote
         * transport. A process crash cannot authorize
         * another automatic creation.
         */

        record.set('status', 'uncertain')

        record.set(
            'error_code',
            'TRIAL_RECONCILIATION_REQUIRED'
        )

        tx.save(record)

        contract = stored.cat146

    })

    return contract
}

function rejectBeforeRemoteSend(
    app,
    auth,
    administratorId,
    requestId
) {

    authorize(auth, administratorId)

    let rejected = false

    app.runInTransaction((tx) => {

        const record = ownedRequest(
            tx,
            auth,
            requestId
        )

        const stored = readSnapshot(record)

        if (
            record.getString('status') !== 'sending' ||
            record.getString('remote_line_id') ||
            stored.cat146Dispatch
        ) {
            return
        }

        record.set('status', 'rejected')

        record.set(
            'error_code',
            'CAT146_PREPARATION_FAILED'
        )

        tx.save(record)

        rejected = true

    })

    if (!rejected) {

        return pendingResult(requestId)

    }

    return {
        success: false,
        code: 'CAT146_PREPARATION_FAILED',
        requestId,
        retryCreation: true
    }
}


function executeReserved(
    app,
    auth,
    administratorId,
    requestId,
    internalTransport
) {

    authorize(auth, administratorId)

    /*
     * The transport must be supplied by trusted
     * server-side integration, never by an HTTP body.
     */

    if (
        typeof internalTransport !== 'function'
    ) {
        fail('CAT146_TRANSPORT_REQUIRED')
    }

    const record = ownedRequest(
        app,
        auth,
        requestId
    )

    if (
        record.getString('status') !== 'pending'
    ) {
        fail('TRIAL_ALREADY_DISPATCHED')
    }

    const execution = require(
        __hooks + '/xui_trial_execution.js'
    )

    const snapshots = require(
        __hooks + '/xui_trial_cat146_snapshot.js'
    )

    const context = loadContext(
        app,
        auth,
        requestId
    )

    const claimed = execution.claim(
        app,
        auth,
        administratorId,
        requestId
    )

    const payload = {
        ...transport(context),

        packageId: claimed.packageId,

        username: claimed.username,

        password: claimed.password,

        durationSeconds:
            claimed.durationSeconds,

        connections: claimed.connections,

        timezone: context.timezone,

        startedAt: claimed.startedAt
    }

    let contract

    try {

        const prepared = internalTransport({
            operation: 'trial_cat146_prepare',
            ...payload
        })

        if (
            !prepared ||
            prepared.success !== true ||
            prepared.connectionVerified !== true ||
            prepared.code !==
                'CAT146_CONTRACT_PREPARED' ||
            prepared.writeEnabled !== false ||
            prepared.creationVerified !== false
        ) {
            fail('CAT146_PREPARATION_FAILED')
        }

        snapshots.persist(
            app,
            auth,
            administratorId,
            requestId,
            prepared.snapshot
        )

        contract = consumeDispatch(
            app,
            auth,
            administratorId,
            requestId,
            context.revision,
            buildAuthorizationBinding(
                context,
                claimed
            )
        )

    } catch (_) {

        return rejectBeforeRemoteSend(
            app,
            auth,
            administratorId,
            requestId
        )

    }

    let dispatched

    try {

        dispatched = internalTransport({
            operation: 'trial_cat146_dispatch',
            ...payload,
            requestId,
            snapshot: contract
        })

    } catch (_) {

        return pendingResult(requestId)

    }

    if (
        !dispatched ||
        dispatched.success !== false ||
        dispatched.dispatchState !== 'uncertain' ||
        !remoteId(dispatched.remoteLineId)
    ) {

        return pendingResult(requestId)

    }

    execution.markUncertain(
        app,
        auth,
        administratorId,
        requestId,
        dispatched.remoteLineId
    )

    let confirmed

    try {

        confirmed = internalTransport({
            operation: 'trial_cat146_confirm',

            ...transport(context),

            remoteLineId:
                dispatched.remoteLineId,

            username: claimed.username,

            password: claimed.password,

            snapshot: contract
        })

        if (
            !validateConfirmation(
                confirmed,
                dispatched.remoteLineId,
                contract
            )
        ) {

            return pendingResult(requestId)

        }

        return finalize(
            app,
            auth,
            administratorId,
            requestId,
            confirmed
        )

    } catch (_) {

        return pendingResult(requestId)

    }
}

module.exports = {

    buildAuthorizationBinding,

    validateAuthorizationBinding,

    rejectBeforeRemoteSend,


    executeReserved,

    validateConfirmation,

    finalize

}
