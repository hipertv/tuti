/*
 * Internal renewal credentials resolver.
 * Never expose this result through a public HTTP response.
 */

function requireCondition(condition, code) {

    if (!condition) {
        throw new Error(code)
    }

}

function validateId(value) {

    requireCondition(
        typeof value === 'string' &&
        /^[a-z0-9]{15}$/.test(value),
        'INVALID_LOCAL_ID'
    )

}

function resolveTrialCredentials(
    app,
    ownerId,
    clientId,
    decryptTrialCredentials
) {

    validateId(ownerId)
    validateId(clientId)

    requireCondition(
        typeof decryptTrialCredentials === 'function',
        'CREDENTIAL_RESOLVER_REQUIRED'
    )

    const client = app.findRecordById(
        'xui_clients',
        clientId
    )

    requireCondition(
        client.getString('owner') === ownerId,
        'CLIENT_NOT_AVAILABLE'
    )

    requireCondition(
        client.getBool('enabled') &&
        client.getBool('admin_enabled'),
        'CLIENT_STATE_NOT_AUTHORIZED'
    )

    const trialId = client.getString(
        'trial_request'
    )

    validateId(trialId)

    const trial = app.findRecordById(
        'xui_trial_requests',
        trialId
    )

    requireCondition(
        trial.getString('owner') === ownerId &&
        trial.getString('panel') ===
            client.getString('panel') &&
        (
            !client.getBool('is_trial') ||
            trial.getString('plan') ===
                client.getString('plan')
        ) &&
        trial.getString('remote_line_id') ===
            client.getString('remote_line_id') &&
        trial.getString('remote_package_id') ===
            client.getString('remote_package_id') &&
        trial.getString('status') === 'confirmed',
        'TRIAL_BINDING_MISMATCH'
    )

    const binding = {

        ownerId: ownerId,

        panelId: trial.getString('panel'),

        planId: trial.getString('plan'),

        requestId: trial.id

    }

    const ciphertext = trial.getString(
        'credentials_ciphertext'
    )

    requireCondition(
        typeof ciphertext === 'string' &&
        ciphertext.length > 0,
        'CREDENTIALS_NOT_AVAILABLE'
    )

    const credentials = decryptTrialCredentials(
        ciphertext,
        binding
    )

    requireCondition(
        credentials &&
        typeof credentials.username === 'string' &&
        /^[A-Za-z0-9]{8,32}$/.test(
            credentials.username
        ) &&
        typeof credentials.password === 'string' &&
        /^[A-Za-z0-9]{12,64}$/.test(
            credentials.password
        ),
        'INVALID_DECRYPTED_CREDENTIALS'
    )

    requireCondition(
        credentials.username ===
            client.getString('username') &&
        credentials.username ===
            trial.getString('generated_username'),
        'CREDENTIAL_USERNAME_MISMATCH'
    )

    return {

        username: credentials.username,

        password: credentials.password,

        trialId: trial.id,

        panelId: binding.panelId,

        originalPlanId: binding.planId

    }

}

module.exports = {

    resolveTrialCredentials

}
