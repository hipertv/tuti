routerAdd(
    "POST",
    "/backend/v1/xui/clients",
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
                code: "ACCESS_DENIED"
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
                code: "INVALID_REQUEST"
            })

        }

        const allowed = {

            list: [
                "action", "limit", "offset"
            ],

            detail: [
                "action", "clientId"
            ],

            updateContact: [
                "action", "clientId", "contact"
            ],

            renewalOptions: [
                "action", "clientId",
                "limit", "offset"
            ]

        }

        const action = body.action

        if (
            typeof action !== "string" ||
            !Object.prototype.hasOwnProperty.call(
                allowed,
                action
            )
        ) {

            return e.json(400, {
                success: false,
                code: "CLIENT_ACTION_NOT_ALLOWED",
                writeEnabled: false
            })

        }

        if (
            !Object.keys(body).every(
                key => allowed[action].includes(key)
            )
        ) {

            return e.json(400, {
                success: false,
                code: "REQUEST_FIELD_NOT_ALLOWED"
            })

        }

        const service = require(
            __hooks + "/xui_clients_service.js"
        )

        const limit =
            body.limit === undefined ?
            100 : body.limit

        const offset =
            body.offset === undefined ?
            0 : body.offset

        try {

            if (action === "list") {

                return e.json(
                    200,
                    service.listClients(
                        e.app,
                        e.auth,
                        administratorId,
                        limit,
                        offset
                    )
                )

            }

            if (action === "detail") {

                return e.json(200, {

                    success: true,

                    code: "XUI_CLIENT_DETAIL_OK",

                    client: service.getClient(
                        e.app,
                        e.auth,
                        administratorId,
                        body.clientId
                    )

                })

            }

            if (action === "updateContact") {

                return e.json(
                    200,
                    service.updateContact(
                        e.app,
                        e.auth,
                        administratorId,
                        body.clientId,
                        body.contact
                    )
                )

            }

            if (action === "renewalOptions") {

                return e.json(
                    200,
                    service.renewalOptions(
                        e.app,
                        e.auth,
                        administratorId,
                        body.clientId,
                        limit,
                        offset
                    )
                )

            }

        } catch (error) {

            const raw = String(error)

            const errors = [

                "ACCESS_DENIED",
                "INVALID_RECORD_ID",
                "INVALID_PAGINATION",
                "INVALID_CONTACT_INPUT",
                "CONTACT_FIELD_NOT_ALLOWED",
                "INVALID_CONTACT_FIELD",
                "INVALID_NOTIFICATION_OPTION",
                "INVALID_WHATSAPP",
                "INVALID_EMAIL",
                "WHATSAPP_REQUIRED_FOR_NOTIFICATIONS"

            ]

            const code = errors.find(
                item =>
                    raw === item ||
                    raw === "Error: " + item
            )

            if (code) {

                return e.json(
                    code === "ACCESS_DENIED" ?
                    403 : 400,
                    {
                        success: false,
                        code
                    }
                )

            }

            return e.json(500, {
                success: false,
                code: "XUI_CLIENT_OPERATION_FAILED"
            })

        }

        return e.json(400, {
            success: false,
            code: "CLIENT_ACTION_NOT_ALLOWED"
        })

    },

    $apis.requireAuth("users"),

    $apis.bodyLimit(32768)

)
