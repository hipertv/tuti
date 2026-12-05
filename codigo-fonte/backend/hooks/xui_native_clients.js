/*
 * Native XUI client registry.
 * Internal server-side module.
 * No remote writes or public collection access.
 */

function requireCondition(value, code) {

    if (!value) {
        throw new Error(code)
    }

}

function validRemoteId(value) {

    return (
        typeof value === 'string' &&
        /^[1-9][0-9]{0,9}$/.test(value) &&
        Number(value) <= 2147483647
    )

}

function registerConfirmedTrial(tx, trial) {

    requireCondition(
        trial &&
        trial.collection().name === 'xui_trial_requests' &&
        trial.getString('status') === 'confirmed',
        'CONFIRMED_TRIAL_REQUIRED'
    )

    const ownerId = trial.getString('owner')
    const panelId = trial.getString('panel')
    const planId = trial.getString('plan')

    const lineId = trial.getString('remote_line_id')

    const packageId = trial.getString(
        'remote_package_id'
    )

    requireCondition(
        validRemoteId(lineId) &&
        validRemoteId(packageId),
        'INVALID_REMOTE_ID'
    )

    const plan = tx.findRecordById(
        'xui_plans',
        planId
    )

    requireCondition(
        plan.getString('owner') === ownerId &&
        plan.getString('panel') === panelId &&
        plan.getString('remote_package_id') ===
            packageId &&
        plan.getBool('is_test') === true,
        'INVALID_CLIENT_PLAN_BINDING'
    )

    const snapshot = JSON.parse(
        trial.getString('plan_snapshot')
    )

    requireCondition(
        snapshot &&
        snapshot.cat146 &&
        validRemoteId(snapshot.cat146.ownerId) &&
        snapshot.cat146.packageId === packageId,
        'INVALID_REMOTE_SNAPSHOT'
    )

    const username = trial.getString(
        'generated_username'
    )

    requireCondition(
        /^[A-Za-z0-9]{8,32}$/.test(username),
        'INVALID_CLIENT_USERNAME'
    )

    const expiry = trial.getInt(
        'confirmed_expiry'
    )

    const connections = trial.getInt(
        'connections'
    )

    requireCondition(
        Number.isInteger(expiry) &&
        expiry > 0 &&
        expiry <= 4102444800 &&
        Number.isInteger(connections) &&
        connections >= 1 &&
        connections <= 1000,
        'INVALID_CLIENT_STATE'
    )

    requireCondition(
        snapshot.cat146.connections === connections,
        'INVALID_CONNECTION_BINDING'
    )

    const existing = tx.findRecordsByFilter(
        'xui_clients',
        'panel = {:panel} && remote_line_id = {:line}',
        '',
        2,
        0,
        {
            panel: panelId,
            line: lineId
        }
    )

    requireCondition(
        existing.length <= 1,
        'DUPLICATE_REMOTE_CLIENT'
    )

    if (existing.length === 1) {

        const client = existing[0]

        requireCondition(
            client.getString('owner') === ownerId &&
            client.getString('trial_request') === trial.id,
            'CLIENT_OWNERSHIP_CONFLICT'
        )

        // Never overwrite an existing client from
        // an old trial creation snapshot.

        return {
            id: client.id,
            created: false
        }

    }

    const collection = tx.findCollectionByNameOrId(
        'xui_clients'
    )

    const client = new Record(collection)

    client.set('owner', ownerId)
    client.set('panel', panelId)
    client.set('plan', planId)

    client.set('trial_request', trial.id)

    client.set('remote_line_id', lineId)
    client.set('remote_package_id', packageId)

    client.set(
        'remote_owner_id',
        snapshot.cat146.ownerId
    )

    client.set('username', username)

    client.set('expires_epoch', expiry)
    client.set('connections', connections)

    client.set('is_trial', true)
    client.set('enabled', true)
    client.set('admin_enabled', true)

    client.set(
        'adult_content',
        trial.getBool('adult_content')
    )

    client.set('notify_expiry', false)

    client.set('source', 'quick_test')

    client.set('sync_status', 'pending')

    tx.save(client)

    return {
        id: client.id,
        created: true
    }

}

module.exports = {

    registerConfirmedTrial

}
