/*
 * Native XUI clients service.
 * No remote writes.
 * No password or integration credentials returned.
 */

function fail(code) {
    throw new Error(code)
}

function check(condition, code) {
    if (!condition) fail(code)
}

function authorize(auth, administratorId) {

    check(
        auth &&
        auth.collection().name === 'users' &&
        auth.id === administratorId,
        'ACCESS_DENIED'
    )

}

function validateId(value) {

    check(
        typeof value === 'string' &&
        /^[a-zA-Z0-9_-]{1,64}$/.test(value),
        'INVALID_RECORD_ID'
    )

    return value

}

function ownedClient(app, auth, clientId) {

    const record = app.findRecordById(
        'xui_clients',
        validateId(clientId)
    )

    check(
        record.getString('owner') === auth.id,
        'ACCESS_DENIED'
    )

    return record

}

function operationalStatus(record) {

    if (
        record.getString('sync_status') ===
            'remote_missing'
    ) {
        return 'REMOTE_MISSING'
    }

    if (
        record.getString('sync_status') ===
            'divergent'
    ) {
        return 'DIVERGENT'
    }

    if (
        !record.getBool('enabled') ||
        !record.getBool('admin_enabled')
    ) {
        return 'BLOCKED'
    }

    if (
        record.getInt('expires_epoch') <=
        Math.floor(Date.now() / 1000)
    ) {
        return 'EXPIRED'
    }

    return 'ACTIVE'

}

function publicClient(app, record) {

    const panel = app.findRecordById(
        'xui_panels',
        record.getString('panel')
    )

    let planName = ''
    let planPrice = null

    const planId = record.getString('plan')

    if (planId) {

        const plan = app.findRecordById(
            'xui_plans',
            planId
        )

        check(
            plan.getString('owner') ===
                record.getString('owner') &&
            plan.getString('panel') === panel.id,
            'INVALID_CLIENT_PLAN_BINDING'
        )

        planName = plan.getString('name')

        planPrice = plan.getFloat('price')

    }

    const expiresAt = record.getInt(
        'expires_epoch'
    )

    return {

        id: record.id,

        remoteLineId:
            record.getString('remote_line_id'),

        remotePackageId:
            record.getString('remote_package_id'),

        panelId: panel.id,

        serverName: panel.getString('name'),

        planId,

        planName,

        planPrice,

        username:
            record.getString('username'),

        name:
            record.getString('name'),

        whatsapp:
            record.getString('whatsapp'),

        telegram:
            record.getString('telegram'),

        email:
            record.getString('email'),

        notes:
            record.getString('notes'),

        connections:
            record.getInt('connections'),

        isTrial:
            record.getBool('is_trial'),

        enabled:
            record.getBool('enabled'),

        adminEnabled:
            record.getBool('admin_enabled'),

        adultContent:
            record.getBool('adult_content'),

        notifyExpiry:
            record.getBool('notify_expiry'),

        expiresAt,

        expiresIso:
            new Date(expiresAt * 1000).toISOString(),

        status:
            operationalStatus(record),

        syncStatus:
            record.getString('sync_status'),

        lastSyncAt:
            record.getString('last_sync_at'),

        source:
            record.getString('source'),

        created:
            record.getString('created'),

        updated:
            record.getString('updated'),

        renewalWriteEnabled: false

    }

}

function listClients(
    app,
    auth,
    administratorId,
    limit,
    offset
) {

    authorize(auth, administratorId)

    check(
        Number.isInteger(limit) &&
        limit >= 1 &&
        limit <= 100 &&
        Number.isInteger(offset) &&
        offset >= 0 &&
        offset <= 1000000,
        'INVALID_PAGINATION'
    )

    const records = app.findRecordsByFilter(
        'xui_clients',
        'owner = {:owner}',
        '-created,-id',
        limit + 1,
        offset,
        {
            owner: auth.id
        }
    )

    const hasMore = records.length > limit

    const selected = records.slice(0, limit)

    return {

        success: true,

        code: 'XUI_CLIENTS_OK',

        records: selected.map(
            record => publicClient(app, record)
        ),

        count: selected.length,

        hasMore,

        limit,

        offset

    }

}

function getClient(
    app,
    auth,
    administratorId,
    clientId
) {

    authorize(auth, administratorId)

    return publicClient(
        app,
        ownedClient(app, auth, clientId)
    )

}

function boundedText(value, max) {

    check(
        typeof value === 'string' &&
        value.length <= max &&
        !/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/.test(
            value
        ),
        'INVALID_CONTACT_FIELD'
    )

    return value.trim()

}

function updateContact(
    app,
    auth,
    administratorId,
    clientId,
    input
) {

    authorize(auth, administratorId)

    check(
        input &&
        typeof input === 'object' &&
        !Array.isArray(input),
        'INVALID_CONTACT_INPUT'
    )

    const allowed = [
        'name',
        'whatsapp',
        'telegram',
        'email',
        'notes',
        'notifyExpiry'
    ]

    const keys = Object.keys(input)

    check(
        keys.length > 0 &&
        keys.every(key => allowed.includes(key)),
        'CONTACT_FIELD_NOT_ALLOWED'
    )

    const changes = {}

    for (const key of keys) {

        if (key === 'notifyExpiry') {

            check(
                typeof input[key] === 'boolean',
                'INVALID_NOTIFICATION_OPTION'
            )

            changes.notify_expiry = input[key]

            continue

        }

        const limits = {
            name: 200,
            whatsapp: 40,
            telegram: 100,
            email: 254,
            notes: 10000
        }

        let value = boundedText(
            input[key],
            limits[key]
        )

        if (key === 'whatsapp' && value) {

            check(
                /^[0-9+(). -]+$/.test(value),
                'INVALID_WHATSAPP'
            )

            value = value.replace(/\D/g, '')

            check(
                /^[1-9][0-9]{7,14}$/.test(value),
                'INVALID_WHATSAPP'
            )

        }

        if (key === 'email' && value) {

            check(
                /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(
                    value
                ),
                'INVALID_EMAIL'
            )

        }

        changes[key] = value

    }

    let result

    app.runInTransaction(tx => {

        const client = ownedClient(
            tx,
            auth,
            clientId
        )

        for (const key of Object.keys(changes)) {

            client.set(key, changes[key])

        }

        check(
            !client.getBool('notify_expiry') ||
            !!client.getString('whatsapp'),
            'WHATSAPP_REQUIRED_FOR_NOTIFICATIONS'
        )

        tx.save(client)

        result = publicClient(tx, client)

    })

    return {

        success: true,

        code: 'XUI_CLIENT_CONTACT_SAVED',

        client: result

    }

}

function renewalOptions(
    app,
    auth,
    administratorId,
    clientId,
    limit,
    offset
) {

    authorize(auth, administratorId)

    check(
        Number.isInteger(limit) &&
        limit >= 1 &&
        limit <= 100 &&
        Number.isInteger(offset) &&
        offset >= 0 &&
        offset <= 1000000,
        'INVALID_PAGINATION'
    )

    const client = ownedClient(
        app,
        auth,
        clientId
    )

    const plans = app.findRecordsByFilter(
        'xui_plans',

        'owner = {:owner} && ' +
        'panel = {:panel} && ' +
        'remote_package_id = {:package} && ' +
        'connections = {:connections} && ' +
        'adult_content = {:adult} && ' +
        'is_test = false && ' +
        'status = "active" && ' +
        'execution_status != "blocked"',

        'sort_order,name,id',

        limit + 1,

        offset,

        {

            owner: auth.id,

            panel: client.getString('panel'),

            package:
                client.getString('remote_package_id'),

            connections:
                client.getInt('connections'),

            adult:
                client.getBool('adult_content')

        }
    )

    const options = plans.slice(0, limit).map(
        plan => ({

            id: plan.id,

            name: plan.getString('name'),

            durationValue:
                plan.getInt('duration_value'),

            durationUnit:
                plan.getString('duration_unit'),

            connections:
                plan.getInt('connections'),

            price:
                plan.getFloat('price'),

            configuredCredits:
                plan.getInt('credits'),

            remotePackageId:
                plan.getString('remote_package_id'),

            adultContent:
                plan.getBool('adult_content'),

            executionStatus:
                plan.getString('execution_status'),

            writeEnabled: false

        })
    )

    return {

        success: true,

        code: 'XUI_RENEWAL_OPTIONS_OK',

        client: publicClient(app, client),

        options,

        hasMore: plans.length > limit,

        writeEnabled: false,

        requiresRemoteValidation: true

    }

}

module.exports = {

    listClients,

    getClient,

    updateContact,

    renewalOptions

}
