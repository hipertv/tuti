routerAdd(
    "POST",
    "/backend/v1/xui/client-access",
    (e) => {

        e.response.header().set(
            "Cache-Control",
            "no-store, private, max-age=0"
        )

        e.response.header().set(
            "Pragma",
            "no-cache"
        )

        const admin = "!SEM_AUTORIZACAO_DE_ORIGEM!"

        if (
            !e.auth ||
            e.auth.collection().name !== "users" ||
            e.auth.id !== admin
        ) {

            return e.json(403, {
                success: false,
                code: "ACCESS_DENIED"
            })

        }

        const body = new DynamicModel({
            clientId: ""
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
            typeof body.clientId !== "string" ||
            !/^[a-z0-9]{15}$/.test(body.clientId)
        ) {

            return e.json(400, {
                success: false,
                code: "INVALID_CLIENT_ID"
            })

        }

        try {

            const accessService = require(
                __hooks + "/xui_client_access.js"
            )

            const trialCrypto = require(
                __hooks + "/xui_trial_crypto.js"
            )

            const crypto = require(
                __hooks + "/xui_crypto.js"
            )

            const registration = require(
                __hooks + "/xui_registration.js"
            )

            const executor = require(
                __hooks + "/xui_client_access_executor.js"
            )

            const access = accessService.recoverAccess(
                $app,
                e.auth,
                admin,
                body.clientId,
                trialCrypto.decryptTrialCredentials
            )

            const client = $app.findRecordById(
                "xui_clients",
                body.clientId
            )

            if (
                client.getString("owner") !== e.auth.id
            ) {

                throw new Error("ACCESS_DENIED")

            }

            const panel = $app.findRecordById(
                "xui_panels",
                client.getString("panel")
            )

            const credential = $app.findRecordById(
                "xui_credentials",
                panel.getString("credential_ref")
            )

            if (
                credential.getString("panel") !== panel.id ||
                credential.getInt("key_version") !== 1
            ) {

                throw new Error(
                    "INVALID_CREDENTIAL_REFERENCE"
                )

            }

            const api = crypto.decryptCredentials(
                credential.getString("ciphertext"),
                panel.id
            )

            const endpoint =
                registration.normalizeEndpoint(
                    panel.getString("base_url")
                        .replace(/\/+$/, "") +
                    "/" + api.accessCode + "/"
                )

            const verified =
                executor.executeAccessVerification({

                    operation:
                        "client_access_verify",

                    ownerId: e.auth.id,

                    clientId: body.clientId,

                    endpoint: endpoint.endpoint,

                    apiKey: api.apiKey,

                    allowHttp: endpoint.allowHttp,

                    username: access.username,

                    password: access.password,

                    timezone: access.timezone

                })

            if (
                verified.success !== true ||
                verified.remoteVerified !== true
            ) {

                const allowed = [
                    "CLIENT_DATA_CHANGED",
                    "REMOTE_CREDENTIAL_MISMATCH",
                    "CLIENT_NOT_AVAILABLE"
                ]

                return e.json(409, {

                    success: false,

                    code: allowed.includes(
                        verified.code
                    )
                        ? verified.code
                        : "ACCESS_VERIFICATION_UNAVAILABLE"

                })

            }

            const fresh =
                accessService.recoverAccess(
                    $app,
                    e.auth,
                    admin,
                    body.clientId,
                    trialCrypto.decryptTrialCredentials
                )

            if (
                JSON.stringify(access) !==
                    JSON.stringify(fresh) ||
                verified.clientId !== fresh.clientId ||
                verified.remoteLineId !== fresh.remoteLineId ||
                verified.expiresAt !== fresh.expiresAt ||
                verified.connections !== fresh.connections ||
                verified.isTrial !== fresh.isTrial
            ) {

                return e.json(409, {

                    success: false,

                    code: "CLIENT_DATA_CHANGED"

                })

            }

            return e.json(200, {

                ...fresh,

                code: "CLIENT_ACCESS_VERIFIED",

                remoteVerified: true,

                enabled: verified.enabled,

                adminEnabled: verified.adminEnabled

            })

        } catch (_) {

            return e.json(409, {

                success: false,

                code: "CLIENT_ACCESS_UNAVAILABLE"

            })

        }

    },

    $apis.bodyLimit(4096),

    $apis.requireAuth("users")
)
