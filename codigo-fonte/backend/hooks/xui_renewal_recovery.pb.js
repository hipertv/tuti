routerAdd(

    "POST",

    "/backend/v1/xui/renewals/recover",

    (e) => {

        e.response.header().set(
            "Cache-Control",
            "no-store"
        )

        if (!e.auth) {

            return e.json(401, {

                success: false,

                code: "AUTHENTICATION_REQUIRED"

            })

        }

        if (

            e.auth.collection().name !== "users" ||

            e.auth.id !== "!SEM_AUTORIZACAO_DE_ORIGEM!"

        ) {

            return e.json(403, {

                success: false,

                code: "ACCESS_DENIED"

            })

        }

        let body

        try {

            body = e.requestInfo().body

            if (

                !body ||

                Object.keys(body).length !== 2 ||

                Object.keys(body).some(

                    key => ![
                        "clientId",
                        "requestId"
                    ].includes(key)

                ) ||

                typeof body.clientId !== "string" ||

                typeof body.requestId !== "string" ||

                !/^[a-z0-9]{15}$/.test(
                    body.clientId
                ) ||

                !/^[A-Za-z0-9_-]{16,64}$/.test(
                    body.requestId
                )

            ) {

                throw new Error(
                    "INVALID_REQUEST_FIELDS"
                )

            }

        } catch (_) {

            return e.json(400, {

                success: false,

                code: "INVALID_REQUEST_FIELDS",

                retryAllowed: false

            })

        }

        try {

            const flow = require(

                "/srv/gestor-isolado/" +

                "domain-v1/xui-renewal-engine/" +

                "xui_renewal_sync_flow.js"

            )

            const result = flow.synchronizeRenewal(

                e.app,

                e.auth,

                body.clientId,

                body.requestId

            )

            if (

                result.success === true &&

                result.code ===
                    "XUI_RENEWAL_SYNCHRONIZED" &&

                result.clientId ===
                    body.clientId &&

                result.requestId ===
                    body.requestId &&

                result.synchronized === true

            ) {

                return e.json(200, {

                    success: true,

                    code: "XUI_RENEWAL_SYNCHRONIZED",

                    clientId: result.clientId,

                    requestId: result.requestId,

                    planId: result.planId,

                    expiresAt: result.expiresAt,

                    isTrial: false,

                    synchronized: true,

                    remoteRenewalRepeated: false,

                    retryAllowed: false

                })

            }

            if (

                result.code ===
                    "RENEWAL_PROOF_NOT_AVAILABLE"

            ) {

                return e.json(409, {

                    success: false,

                    code: "RENEWAL_PROOF_NOT_AVAILABLE",

                    remoteRenewalRepeated: false,

                    retryAllowed: false

                })

            }

        
} catch (error) {

    const safeCodes = [
        "ACCESS_DENIED",
        "INVALID_RENEWAL_PROOF",
        "CLIENT_OR_PLAN_BINDING_MISMATCH",
        "CLIENT_STATE_CHANGED",
        "CLIENT_REVISION_CHANGED",
        "LOCAL_SYNCHRONIZATION_FAILED",
        "LOCAL_SYNC_NOT_CONFIRMED",
        "REQUEST_TOO_LARGE",
        "RESPONSE_TOO_LARGE",
        "INVALID_EXECUTOR_RESPONSE"
    ]

    const message = String(error)

    let code = "UNCLASSIFIED_EXCEPTION"

    for (const candidate of safeCodes) {

        if (message.includes(candidate)) {

            code = candidate
            break

        }

    }

    if (code === "UNCLASSIFIED_EXCEPTION") {

        if (/TypeError/i.test(message)) {

            code = "JS_TYPE_ERROR"

        } else if (/ReferenceError/i.test(message)) {

            code = "JS_REFERENCE_ERROR"

        } else if (/database is locked/i.test(message)) {

            code = "DATABASE_LOCKED"

        } else if (/readonly database/i.test(message)) {

            code = "DATABASE_READONLY"

        } else if (/permission denied/i.test(message)) {

            code = "PERMISSION_DENIED"

        } else if (/cannot find module/i.test(message)) {

            code = "MODULE_NOT_FOUND"

        }

    }

    console.log(
        "GESTOR_RENEWAL_RECOVERY_ERROR:",
        code
    )

}


        return e.json(409, {

            success: false,

            code: "RENEWAL_SYNCHRONIZATION_PENDING",

            requestId: body.requestId,

            remoteRenewalRepeated: false,

            retryAllowed: false

        })

    },

    $apis.bodyLimit(4096)

)
