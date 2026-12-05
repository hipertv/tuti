routerAdd(

    "POST",

    "/backend/v1/xui/renewals/dispatch",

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

            const expected = [

                "clientId",

                "planId",

                "requestId",

                "confirmation"

            ]

            if (

                !body ||

                Object.keys(body).length !==
                    expected.length ||

                Object.keys(body).some(
                    key => !expected.includes(key)
                )

            ) {

                throw new Error(
                    "INVALID_REQUEST_FIELDS"
                )

            }

            if (

                typeof body.clientId !== "string" ||

                typeof body.planId !== "string" ||

                typeof body.requestId !== "string" ||

                !/^[a-z0-9]{15}$/.test(body.clientId) ||

                !/^[a-z0-9]{15}$/.test(body.planId) ||

                !/^[A-Za-z0-9_-]{16,64}$/.test(
                    body.requestId
                )

            ) {

                throw new Error(
                    "INVALID_REQUEST_ID"
                )

            }

        } catch (_) {

            return e.json(400, {

                success: false,

                code: "INVALID_REQUEST_FIELDS",

                dispatchState: "not_sent",

                retryAllowed: false

            })

        }

        if (
            body.confirmation !== "CONFIRM_RENEWAL"
        ) {

            return e.json(400, {

                success: false,

                code: "EXPLICIT_CONFIRMATION_REQUIRED",

                dispatchState: "not_sent",

                retryAllowed: false

            })

        }

        const runtime =

            "/srv/gestor-isolado/" +

            "domain-v1/xui-renewal-engine/"

        let payload

        try {

            const resolver = require(

                runtime +

                "xui_renewal_dispatch_payload.js"

            )

            payload = resolver.prepareDispatchPayload(

                e.app,

                e.auth,

                body

            )

        } catch (_) {

            return e.json(400, {

                success: false,

                code: "RENEWAL_PRECONDITION_FAILED",

                dispatchState: "not_sent",

                retryAllowed: false

            })

        }

        try {

            const executor = require(

                runtime +

                "xui_renewal_dispatch_executor.js"

            )

            const result = executor.executeDispatch(
                payload
            )

            if (

                result.success === false &&

                result.code ===
                    "RENEWAL_POLICY_DISABLED" &&

                result.dispatchState === "not_sent"

            ) {

                return e.json(409, {

                    success: false,

                    code: "RENEWAL_POLICY_DISABLED",

                    dispatchState: "not_sent",

                    retryAllowed: false

                })

            }

            if (

                result.success === true &&

                result.code ===
                    "XUI_RENEWAL_CONFIRMED" &&

                result.dispatchState ===
                    "confirmed" &&

                result.requestId ===
                    body.requestId &&

                result.clientId ===
                    body.clientId &&

                result.planId ===
                    body.planId &&

                result.credentialsPreserved === true &&

                result.restrictionsPreserved === true &&

                result.isTrial === false &&

                result.localSynchronizationRequired === true &&

                Number.isSafeInteger(
                    result.expiresAt
                )

            ) {

                try {

                    const flow = require(
                        runtime + "xui_renewal_sync_flow.js"
                    )

                    const synchronized =
                        flow.synchronizeRenewal(

                            e.app,

                            e.auth,

                            body.clientId,

                            body.requestId

                        )

                    if (

                        synchronized.success === true &&

                        synchronized.code ===
                            "XUI_RENEWAL_SYNCHRONIZED" &&

                        synchronized.requestId ===
                            body.requestId &&

                        synchronized.clientId ===
                            body.clientId &&

                        synchronized.planId ===
                            body.planId &&

                        synchronized.expiresAt ===
                            result.expiresAt &&

                        synchronized.synchronized === true

                    ) {

                        return e.json(200, {

                            success: true,

                            code: "XUI_RENEWAL_SYNCHRONIZED",

                            requestId: body.requestId,

                            clientId: body.clientId,

                            planId: body.planId,

                            expiresAt: synchronized.expiresAt,

                            isTrial: false,

                            synchronized: true,

                            dispatchState: "confirmed",

                            localSynchronizationRequired: false,

                            retryAllowed: false

                        })

                    }

                } catch (_) {

                    // Remote renewal is already confirmed.
                    // Only local synchronization may be recovered.

                }

                return e.json(202, {

                    success: true,

                    code: "XUI_RENEWAL_CONFIRMED",

                    requestId: result.requestId,

                    clientId: result.clientId,

                    planId: result.planId,

                    expiresAt: result.expiresAt,

                    dispatchState: "confirmed",

                    localSynchronizationRequired: true,

                    retryAllowed: false

                })

            }

        } catch (_) {}

        return e.json(409, {

            success: false,

            code: "RENEWAL_RECONCILIATION_REQUIRED",

            requestId: body.requestId,

            dispatchState: "unknown",

            retryAllowed: false

        })

    },

    $apis.bodyLimit(8192)

)
