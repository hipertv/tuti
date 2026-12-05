/*
 * Gestor - Client access recovery.
 * Read-only local records.
 * Never creates or renews remote accounts.
 */

function check(condition, code) {

    if (!condition) {

        throw new Error(code)

    }

}

function recoverAccess(
    app,
    auth,
    administratorId,
    clientId,
    decryptCredentials
) {

    check(
        auth &&
        auth.collection().name === "users" &&
        auth.id === administratorId,
        "ACCESS_DENIED"
    )

    check(
        typeof clientId === "string" &&
        /^[a-z0-9]{15}$/.test(clientId),
        "INVALID_CLIENT_ID"
    )

    check(
        typeof decryptCredentials === "function",
        "ACCESS_CRYPTO_UNAVAILABLE"
    )

    const client = app.findRecordById(
        "xui_clients",
        clientId
    )

    check(
        client.getString("owner") === auth.id,
        "ACCESS_DENIED"
    )

    const panelId = client.getString("panel")

    const planId = client.getString("plan")

    const trialId = client.getString("trial_request")

    check(
        panelId && planId && trialId,
        "ACCESS_RECORD_UNAVAILABLE"
    )

    check(
        client.getString("source") === "quick_test",
        "ACCESS_SOURCE_UNSUPPORTED"
    )

    check(
        client.getString("sync_status") !== "divergent" &&
        client.getString("sync_status") !== "remote_missing",
        "ACCESS_REQUIRES_VERIFICATION"
    )

    const trial = app.findRecordById(
        "xui_trial_requests",
        trialId
    )

    check(
        trial.getString("owner") === auth.id &&
        trial.getString("panel") === panelId &&
        trial.getString("status") === "confirmed" &&
        trial.getString("remote_line_id") ===
            client.getString("remote_line_id") &&
        trial.getString("remote_package_id") ===
            client.getString("remote_package_id") &&
        trial.getString("generated_username") ===
            client.getString("username"),
        "INVALID_ACCESS_BINDING"
    )

    const originalPlanId =
        trial.getString("plan")

    check(
        !!originalPlanId,
        "INVALID_ORIGINAL_PLAN"
    )

    const plan = app.findRecordById(
        "xui_plans",
        planId
    )

    check(
        plan.getString("owner") === auth.id &&
        plan.getString("panel") === panelId &&
        plan.getString("remote_package_id") ===
            client.getString("remote_package_id"),
        "INVALID_CURRENT_PLAN"
    )

    const config = app.findFirstRecordByData(
        "xui_panel_configuration",
        "panel",
        panelId
    )

    check(
        config.getString("panel") === panelId,
        "INVALID_ACCESS_CONFIGURATION"
    )

    const expiresAt = client.getInt(
        "expires_epoch"
    )

    const connections = client.getInt(
        "connections"
    )

    check(
        Number.isSafeInteger(expiresAt) &&
        expiresAt > 0 &&
        Number.isInteger(connections) &&
        connections > 0,
        "INVALID_ACCESS_METADATA"
    )

    const credentials = decryptCredentials(
        trial.getString("credentials_ciphertext"),
        {
            ownerId: auth.id,
            panelId,
            planId: originalPlanId,
            requestId: trial.id
        }
    )

    check(
        credentials &&
        credentials.username ===
            client.getString("username") &&
        typeof credentials.password === "string" &&
        credentials.password.length > 0,
        "ACCESS_CREDENTIAL_MISMATCH"
    )

    return {

        success: true,

        code: "XUI_CLIENT_ACCESS_SAVED",

        clientId: client.id,

        remoteLineId:
            client.getString("remote_line_id"),

        username: credentials.username,

        password: credentials.password,

        expiresAt,

        connections,

        planName:
            plan.getString("name"),

        packageName:
            plan.getString("remote_package_name"),

        planPrice:
            plan.getFloat("price"),

        templateText:
            plan.getString("template_text") ||
            config.getString("trial_template"),

        dns:
            config.getString("primary_dns"),

        timezone:
            config.getString("timezone"),

        isTrial:
            client.getBool("is_trial"),

        credentialSource: "saved_encrypted",

        remoteVerified: false

    }

}

module.exports = {
    recoverAccess
}
