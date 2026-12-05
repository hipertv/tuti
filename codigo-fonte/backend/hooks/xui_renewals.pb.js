routerAdd(

    "POST",

    "/backend/v1/xui/renewals",

    (e) => {

        const administratorId =
            "!SEM_AUTORIZACAO_DE_ORIGEM!"

        e.response.header().set(
            "Cache-Control",
            "no-store"
        )

        if (
            !e.auth ||
            e.auth.collection().name !== "users" ||
            e.auth.id !== administratorId
        ) {

            return e.json(403, {

                success: false,

                code: "ACCESS_DENIED",

                writeEnabled: false

            })

        }

        const body = e.requestInfo().body

        if (
            !body ||
            typeof body !== "object" ||
            Array.isArray(body)
        ) {

            return e.json(400, {

                success: false,

                code: "INVALID_REQUEST",

                writeEnabled: false

            })

        }

        const allowed = {

            health: ["action"],

            confirm: [

                "action",

                "clientId",

                "planId",

                "requestId",

                "confirmation"

            ],


            validate: [

                "action",

                "clientId",

                "planId",

                "requestId"

            ]

        }

        if (
            typeof body.action !== "string" ||
            !Object.prototype.hasOwnProperty.call(
                allowed,
                body.action
            )
        ) {

            return e.json(400, {

                success: false,

                code: "RENEWAL_ACTION_NOT_ALLOWED",

                writeEnabled: false

            })

        }

        const expected = allowed[body.action]

        if (
            Object.keys(body).length !==
                expected.length ||

            !Object.keys(body).every(
                key => expected.includes(key)
            )
        ) {

            return e.json(400, {

                success: false,

                code: "REQUEST_FIELD_NOT_ALLOWED",

                writeEnabled: false

            })

        }

        if (body.action === "validate" || body.action === "confirm") {

            if (
                typeof body.clientId !== "string" ||

                !/^[a-z0-9]{15}$/.test(
                    body.clientId
                ) ||

                typeof body.planId !== "string" ||

                !/^[a-z0-9]{15}$/.test(
                    body.planId
                ) ||

                typeof body.requestId !== "string" ||

                !/^[A-Za-z0-9_-]{16,64}$/.test(
                    body.requestId
                )
            ) {

                return e.json(400, {

                    success: false,

                    code: "INVALID_REQUEST_ID",

                    writeEnabled: false

                })

            }

        }

        try {

            const executor = require(
                __hooks +
                "/xui_renewal_executor.js"
            )

            let payload

            if (body.action === "health") {

                payload = {

                    operation: "health"

                }

            } else if (body.action === "confirm") {

                if (
                    body.confirmation !== "CONFIRM_RENEWAL"
                ) {

                    return e.json(400, {

                        success: false,

                        code: "EXPLICIT_CONFIRMATION_REQUIRED",

                        writeEnabled: false

                    })

                }

                payload = {

                    operation: "confirm_intent",

                    ownerId: e.auth.id,

                    clientId: body.clientId,

                    planId: body.planId,

                    requestId: body.requestId,

                    confirmation: body.confirmation

                }

            } else {

                payload = {

                    operation: "validate_binding",

                    ownerId: e.auth.id,

                    clientId: body.clientId,

                    planId: body.planId,

                    requestId: body.requestId

                }

            }

            const result =
                executor.executeRenewalRequest(
                    payload
                )

            if (result.success !== true) {

                return e.json(400, {

                    success: false,

                    code: result.code,

                    writeEnabled: false

                })

            }

            if (body.action === "health") {

                return e.json(200, {

                    success: true,

                    code: result.code,

                    authenticatedTransport:
                        result.authenticatedTransport
                        === true,

                    policyEnabled:
                        result.policyEnabled
                        === true,

                    writeEnabled: false

                })

            }

            if (body.action === "confirm") {

                if (
                    result.code !==
                        "RENEWAL_CONFIRMATION_REGISTERED" ||

                    result.requestId !== body.requestId ||

                    result.clientId !== body.clientId ||

                    result.planId !== body.planId ||

                    result.confirmationRegistered !== true ||

                    result.writeEnabled !== false ||

                    result.dispatchState !== "not_sent"
                ) {

                    throw new Error(
                        "INVALID_CONFIRMATION_RESPONSE"
                    )

                }

                return e.json(200, {

                    success: true,

                    code: result.code,

                    requestId: result.requestId,

                    clientId: result.clientId,

                    planId: result.planId,

                    price: result.price,

                    confirmationRegistered: true,

                    expiresInSeconds:
                        result.expiresInSeconds,

                    writeEnabled: false,

                    dispatchState: "not_sent"

                })

            }

            if (
                result.clientId !== body.clientId ||

                result.planId !== body.planId ||

                result.dispatchState !== "not_sent" ||

                result.writeEnabled !== false
            ) {

                throw new Error(
                    "RENEWAL_BINDING_MISMATCH"
                )

            }

            return e.json(200, {

                success: true,

                code: result.code,

                clientId: result.clientId,

                planId: result.planId,

                remoteLineId: result.remoteLineId,

                previousExpiry: result.previousExpiry,

                connections: result.connections,

                durationValue: result.durationValue,

                durationUnit: result.durationUnit,

                price: result.price,

                configuredCredits:
                    result.configuredCredits,

                writeEnabled: false,

                dispatchState: "not_sent"

            })

        } catch (_) {

            return e.json(503, {

                success: false,

                code: "RENEWAL_BACKEND_UNAVAILABLE",

                writeEnabled: false

            })

        }

    },

    $apis.requireAuth("users"),

    $apis.bodyLimit(8192)

)
