function fail(code) {
    throw new Error(code)
}

function identifier(value) {
    if (
        typeof value !== 'string' ||
        !/^[1-9][0-9]{0,9}$/.test(value) ||
        Number(value) > 2147483647
    ) {
        fail('INVALID_REMOTE_ID')
    }

    return value
}

function ids(values, max) {
    if (
        !Array.isArray(values) ||
        values.length < 1 ||
        values.length > max
    ) {
        fail('INVALID_REMOTE_IDS')
    }

    for (const value of values) {
        if (
            !Number.isInteger(value) ||
            value < 1 ||
            value > 2147483647
        ) {
            fail('INVALID_REMOTE_IDS')
        }
    }

    return [...new Set(values)]
        .sort((a, b) => a - b)
}

function normalize(input) {

    if (
        !input ||
        typeof input !== 'object'
    ) {
        fail('INVALID_CAT146_SNAPSHOT')
    }

    const outputs = ids(
        input.outputs,
        16
    )

    if (
        JSON.stringify(outputs) !== '[1,2,3]'
    ) {
        fail('INVALID_CAT146_OUTPUTS')
    }

    if (
        !Number.isInteger(input.connections) ||
        input.connections < 1 ||
        input.connections > 1000 ||
        !Number.isInteger(input.expectedExpiry) ||
        input.expectedExpiry < 1 ||
        input.expectedExpiry > 4102444800 ||
        typeof input.timezone !== 'string' ||
        !/^[A-Za-z0-9_+/-]{1,100}$/.test(
            input.timezone
        )
    ) {
        fail('INVALID_CAT146_CONFIGURATION')
    }

    return {
        version: 1,
        profile: 'cat146',
        ownerId: identifier(input.ownerId),
        packageId: identifier(input.packageId),
        bouquets: ids(input.bouquets, 256),
        outputs,
        connections: input.connections,
        expectedExpiry: input.expectedExpiry,
        timezone: input.timezone
    }
}

function persist(
    app,
    auth,
    administratorId,
    requestId,
    input
) {

    if (
        !auth ||
        auth.collection().name !== 'users' ||
        auth.id !== administratorId
    ) {
        fail('ACCESS_DENIED')
    }

    if (
        typeof requestId !== 'string' ||
        !/^[A-Za-z0-9_-]{1,64}$/.test(requestId)
    ) {
        fail('INVALID_REQUEST_ID')
    }

    const clean = normalize(input)

    app.runInTransaction((tx) => {

        const record = tx.findRecordById(
            'xui_trial_requests',
            requestId
        )

        if (
            record.getString('owner') !== auth.id ||
            record.getString('status') !== 'sending' ||
            record.getString('remote_line_id') !== ''
        ) {
            fail('INVALID_TRIAL_STATE')
        }

        if (
            record.getString('remote_package_id')
                !== clean.packageId ||
            record.getInt('connections')
                !== clean.connections ||
            record.getInt('expected_expiry')
                !== clean.expectedExpiry
        ) {
            fail('TRIAL_SNAPSHOT_MISMATCH')
        }

        const config = tx.findFirstRecordByData(
            'xui_panel_configuration',
            'panel',
            record.getString('panel')
        )

        if (
            config.getString('visibility') !== 'active' ||
            config.getString('timezone') !== clean.timezone
        ) {
            fail('PANEL_CONFIGURATION_CHANGED')
        }

        const snapshot = JSON.parse(
            record.getString('plan_snapshot')
        )

        if (
            !snapshot ||
            typeof snapshot !== 'object' ||
            Array.isArray(snapshot) ||
            snapshot.version !== 1 ||
            snapshot.packageId !== clean.packageId ||
            snapshot.configurationUpdated !==
                config.getString('updated')
        ) {
            fail('INVALID_PLAN_SNAPSHOT')
        }

        if (snapshot.cat146) {
            fail('CAT146_SNAPSHOT_ALREADY_SAVED')
        }

        snapshot.cat146 = clean

        record.set('plan_snapshot', snapshot)

        tx.save(record)

    })

    return {
        success: true,
        code: 'CAT146_SNAPSHOT_SAVED'
    }
}

module.exports = {
    normalize,
    persist
}
