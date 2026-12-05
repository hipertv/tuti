function prepareDispatchPayload(
    app,
    auth,
    body
) {

    if (
        !auth ||
        auth.collection().name !== "users" ||
        auth.id !== "!SEM_AUTORIZACAO_DE_ORIGEM!"
    ) {

        throw new Error("ACCESS_DENIED")

    }

    if (
        !body ||
        !/^[a-z0-9]{15}$/.test(body.clientId) ||
        !/^[a-z0-9]{15}$/.test(body.planId) ||
        !/^[A-Za-z0-9_-]{16,64}$/.test(body.requestId)
    ) {

        throw new Error("INVALID_RENEWAL_REQUEST")

    }

    const client = app.findRecordById(

        "xui_clients",

        body.clientId

    )

    const plan = app.findRecordById(

        "xui_plans",

        body.planId

    )

    if (

        client.getString("owner") !== auth.id ||

        plan.getString("owner") !== auth.id ||


        !client.getBool("enabled") ||

        !client.getBool("admin_enabled") ||

        plan.getBool("is_test") ||

        plan.getString("status") !== "active" ||

        plan.getString("execution_status") === "blocked" ||

        plan.getString("panel") !==
            client.getString("panel") ||

        plan.getString("remote_package_id") !==
            client.getString("remote_package_id") ||

        plan.getInt("connections") !==
            client.getInt("connections") ||

        plan.getBool("adult_content") !==
            client.getBool("adult_content") ||

        plan.getInt("duration_value") !== 1 ||

        plan.getString("duration_unit") !== "months"

    ) {

        throw new Error("PLAN_NOT_COMPATIBLE")

    }

    const panel = app.findRecordById(

        "xui_panels",

        client.getString("panel")

    )

    const config = app.findFirstRecordByData(

        "xui_panel_configuration",

        "panel",

        panel.id

    )

    if (
        config.getString("visibility") !== "active"
    ) {

        throw new Error("PANEL_INACTIVE")

    }

    const credential = app.findRecordById(

        "xui_credentials",

        panel.getString("credential_ref")

    )

    if (

        credential.getString("panel") !== panel.id ||

        credential.getInt("key_version") !== 1

    ) {

        throw new Error("INVALID_CREDENTIAL_REFERENCE")

    }

    const crypto = require(

        __hooks + "/xui_crypto.js"

    )

    const trialCrypto = require(

        __hooks + "/xui_trial_crypto.js"

    )

    const registration = require(

        __hooks + "/xui_registration.js"

    )

    const resolver = require(

        "/srv/gestor-isolado/" +

        "domain-v1/xui-renewal-engine/" +

        "xui_renewal_credentials.js"

    )

    const api = crypto.decryptCredentials(

        credential.getString("ciphertext"),

        panel.id

    )

    const access = resolver.resolveTrialCredentials(

        app,

        auth.id,

        client.id,

        trialCrypto.decryptTrialCredentials

    )

    if (

        access.panelId !== panel.id ||

        access.username !==
            client.getString("username")

    ) {

        throw new Error("CLIENT_CREDENTIAL_MISMATCH")

    }

    const endpoint = registration.normalizeEndpoint(

        panel.getString("base_url")
            .replace(/\/+$/, "") +

        "/" + api.accessCode + "/"

    )

    return {

        operation: "renewal_panel_dispatch",

        ownerId: auth.id,

        clientId: client.id,

        planId: plan.id,

        requestId: body.requestId,

        endpoint: endpoint.endpoint,

        apiKey: api.apiKey,

        allowHttp: endpoint.allowHttp,

        username: access.username,

        password: access.password

    }

}

module.exports = {

    prepareDispatchPayload

}
