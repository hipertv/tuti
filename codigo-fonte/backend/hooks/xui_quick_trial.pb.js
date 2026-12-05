/*
 * Gestor XUI - Quick Trial API.
 * Initial availability endpoint.
 * Remote creation remains disabled.
 */

routerAdd(
    "POST",
    "/backend/v1/xui/quick-trial",
    (e) => {

        e.response.header().set(
            "Cache-Control",
            "no-store"
        )

        const administratorId = "!SEM_AUTORIZACAO_DE_ORIGEM!"

        if (!e.auth) {

            return e.json(401, {
                success: false,
                code: "AUTHENTICATION_REQUIRED"
            })

        }

        if (
            e.auth.collection().name !== "users" ||
            e.auth.id !== administratorId
        ) {

            return e.json(403, {
                success: false,
                code: "ACCESS_DENIED"
            })

        }

        const body = new DynamicModel({

            action: "",

            planId: "",

            requestKey: ""

        })

        try {

            e.bindBody(body)

        } catch (_) {

            return e.json(400, {
                success: false,
                code: "INVALID_REQUEST"
            })

        }

        if (
            body.action !== "availability" &&
            body.action !== "create"
        ) {

            return e.json(400, {
                success: false,
                code: "INVALID_ACTION"
            })

        }

        if (
            typeof body.planId !== "string" ||
            !/^[A-Za-z0-9_-]{1,64}$/.test(
                body.planId
            )
        ) {

            return e.json(400, {
                success: false,
                code: "INVALID_PLAN_ID"
            })

        }

        let plan
        let panel
        let config

        try {

            plan = $app.findRecordById(
                "xui_plans",
                body.planId
            )

            if (
                plan.getString("owner") !==
                    e.auth.id ||
                plan.getString("status") !==
                    "active" ||
                !plan.getBool("is_test") ||
                !plan.getBool("show_quick_test")
            ) {

                return e.json(403, {
                    success: false,
                    code: "TRIAL_PLAN_NOT_ALLOWED"
                })

            }

            panel = $app.findRecordById(
                "xui_panels",
                plan.getString("panel")
            )

            config = $app.findFirstRecordByData(
                "xui_panel_configuration",
                "panel",
                panel.id
            )

            if (
                config.getString("visibility") !==
                    "active"
            ) {

                return e.json(409, {
                    success: false,
                    code: "XUI_PANEL_UNAVAILABLE"
                })

            }

        } catch (_) {

            return e.json(404, {
                success: false,
                code: "TRIAL_PLAN_UNAVAILABLE"
            })

        }

        function creationAuthorized() {

            try {

                const policy = JSON.parse(
                    toString(
                        $os.readFile(
                            "/srv/gestor-isolado/" +
                            "domain-v1/xui-engine/" +
                            "cat146-dispatch-policy.json"
                        )
                    )
                )

                if (
                    !policy ||
                    policy.version !== 1 ||
                    !Array.isArray(policy.rules) ||
                    policy.rules.length === 0 ||
                    policy.rules.length > 256
                ) {

                    return false

                }

                const units = {
                    minutes: 60,
                    hours: 3600,
                    days: 86400
                }

                const duration =
                    plan.getInt("duration_value") *
                    units[plan.getString("duration_unit")]

                const connections =
                    plan.getInt("connections")

                if (
                    !Number.isInteger(duration) ||
                    duration < 60 ||
                    duration > 604800 ||
                    connections < 1 ||
                    connections > 1000 ||
                    !config.getString("timezone")
                ) {

                    return false

                }

                const credentials =
                    $app.findRecordById(
                        "xui_credentials",
                        panel.getString("credential_ref")
                    )

                if (
                    credentials.getString("panel") !==
                        panel.id ||
                    credentials.getInt("key_version") !== 1
                ) {

                    return false

                }

                const crypto = require(
                    __hooks + "/xui_crypto.js"
                )

                const registration = require(
                    __hooks + "/xui_registration.js"
                )

                const decoded =
                    crypto.decryptCredentials(
                        credentials.getString("ciphertext"),
                        panel.id
                    )

                const endpoint =
                    registration.normalizeEndpoint(
                        panel.getString("base_url") +
                        "/" +
                        decoded.accessCode +
                        "/"
                    )

                const endpointHash =
                    $security.sha256(endpoint.endpoint)

                const credentialHash =
                    $security.sha256(decoded.apiKey)

                const now =
                    Math.floor(Date.now() / 1000)

                const matches = policy.rules.filter(rule =>

                    rule &&
                    rule.enabled === true &&
                    rule.profile === "cat146" &&
                    rule.endpointHash === endpointHash &&
                    rule.credentialHash === credentialHash &&
                    rule.packageId ===
                        plan.getString("remote_package_id") &&
                    Number.isInteger(
                        rule.maxDurationSeconds
                    ) &&
                    duration <= rule.maxDurationSeconds &&
                    Number.isInteger(
                        rule.maxConnections
                    ) &&
                    connections <= rule.maxConnections &&
                    Number.isInteger(rule.validUntil) &&
                    rule.validUntil > now

                )

                return matches.length === 1

            } catch (_) {

                return false

            }

        }

        const authorized = creationAuthorized()


        if (body.action === "availability") {

            return e.json(200, {

                success: true,

                code: "XUI_QUICK_TRIAL_AVAILABLE",

                planId: plan.id,

                panelId: panel.id,

                planName:
                    plan.getString("name"),

                panelName:
                    panel.getString("name"),

                connections:
                    plan.getInt("connections"),

                durationValue:
                    plan.getInt("duration_value"),

                durationUnit:
                    plan.getString("duration_unit"),

                adultContent:
                    plan.getBool("adult_content"),

                engineInstalled: true,

                creationEnabled: authorized,

                creationVerified: false,

                reason:
                    authorized
                        ? ""
                        : "CAT146_AUTHORIZATION_REQUIRED"

            })

        }

        if (
            typeof body.requestKey !== "string" ||
            !/^[A-Za-z0-9_-]{16,64}$/.test(
                body.requestKey
            )
        ) {

            return e.json(400, {
                success: false,
                code: "INVALID_REQUEST_KEY"
            })

        }

        if (!authorized) {

            return e.json(409, {

                success: false,

                code: "CAT146_AUTHORIZATION_REQUIRED",

                creationEnabled: false,

                retryCreation: false

            })

        }

        const registry = require(
            __hooks + "/xui_trial_registry.js"
        )

        const controller = require(
            __hooks + "/xui_trial_cat146_controller.js"
        )

        const executor = require(
            __hooks + "/xui_trial_executor.js"
        )

        let requestId = ""

        try {

            const reservation = registry.reserve(
                $app,
                e.auth,
                administratorId,
                {
                    planId: plan.id,
                    requestKey: body.requestKey
                }
            )

            requestId = reservation.request.id

            if (!reservation.reused) {

                controller.executeReserved(
                    $app,
                    e.auth,
                    administratorId,
                    requestId,
                    executor.executeRequest
                )

            }

        } catch (_) {

            if (!requestId) {

                return e.json(409, {

                    success: false,

                    code: "TRIAL_RESERVATION_UNAVAILABLE",

                    retryCreation: false

                })

            }

        }

        try {

            const result = registry.getOwnedRequest(
                $app,
                e.auth,
                administratorId,
                requestId
            )

            if (result.status !== "confirmed") {

                return e.json(409, {

                    success: false,

                    code:
                        result.status === "rejected"
                            ? "TRIAL_PREPARATION_FAILED"
                            : "TRIAL_RECONCILIATION_REQUIRED",

                    requestId,

                    status: result.status,

                    retryCreation:
                        result.status === "rejected"

                })

            }

            const record = $app.findRecordById(
                "xui_trial_requests",
                requestId
            )

            if (
                record.getString("owner") !== e.auth.id ||
                record.getString("plan") !== plan.id ||
                record.getString("panel") !== panel.id ||
                !result.remoteLineId ||
                result.confirmedExpiry <=
                    Math.floor(Date.now() / 1000)
            ) {

                throw new Error(
                    "INVALID_CONFIRMED_REQUEST"
                )

            }

            const crypto = require(
                __hooks + "/xui_trial_crypto.js"
            )

            const credentials =
                crypto.decryptTrialCredentials(
                    record.getString(
                        "credentials_ciphertext"
                    ),
                    {
                        ownerId: e.auth.id,
                        panelId: panel.id,
                        planId: plan.id,
                        requestId
                    }
                )

            if (
                credentials.username !==
                    record.getString("generated_username")
            ) {

                throw new Error(
                    "TRIAL_CREDENTIAL_MISMATCH"
                )

            }

            const snapshot = JSON.parse(
                record.getString("plan_snapshot")
            )

            return e.json(200, {

                success: true,

                code: "XUI_TRIAL_CONFIRMED",

                creationVerified: true,

                requestId,

                status: "confirmed",

                username: credentials.username,

                password: credentials.password,

                remoteLineId: result.remoteLineId,

                expiresAt: result.confirmedExpiry,

                connections: result.connections,

                durationSeconds: result.durationSeconds,

                planName: snapshot.planName,

                panelName: panel.getString("name"),

                templateText:
                    plan.getString("template_text") ||
                    config.getString("trial_template"),

                dns:
                    config.getString("primary_dns"),

                timezone:
                    config.getString("timezone"),

                packageName:
                    plan.getString("remote_package_name"),

                planPrice:
                    plan.getFloat("price")

            })

        } catch (_) {

            return e.json(409, {

                success: false,

                code: "TRIAL_RESULT_UNAVAILABLE",

                requestId,

                retryCreation: false

            })

        }

    },

    $apis.bodyLimit(8192),

    $apis.requireAuth("users")
)
