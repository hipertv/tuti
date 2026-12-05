function synchronizeRenewal(app, auth, clientId, requestId) {

    if (

        !auth ||

        auth.collection().name !== "users" ||

        auth.id !== "!SEM_AUTORIZACAO_DE_ORIGEM!" ||

        typeof clientId !== "string" ||

        typeof requestId !== "string" ||

        !/^[a-z0-9]{15}$/.test(clientId) ||

        !/^[A-Za-z0-9_-]{16,64}$/.test(requestId)

    ) {

        throw new Error("ACCESS_DENIED")

    }

    const runtime =
        "/srv/gestor-isolado/" +
        "domain-v1/xui-renewal-engine/"

    console.log("GESTOR_RENEWAL_STAGE: LOAD_EXECUTOR")

    const executor = require(
        runtime + "xui_renewal_sync_executor.js"
    )

    console.log("GESTOR_RENEWAL_STAGE: LOAD_SYNC_MODULE")

    const sync = require(
        runtime + "xui_renewal_client_sync.js"
    )

    const binding = {

        ownerId: auth.id,

        clientId: clientId,

        requestId: requestId

    }

    console.log("GESTOR_RENEWAL_STAGE: READ_PROOF")

    const proof = executor.executeSyncProof({

        ...binding,

        operation: "read_sync_proof"

    })

    if (

        proof.success !== true ||

        proof.code !== "RENEWAL_SYNC_PROOF_OK" ||

        proof.ownerId !== auth.id ||

        proof.clientId !== clientId ||

        proof.requestId !== requestId

    ) {

        return {

            success: false,

            code: "RENEWAL_PROOF_NOT_AVAILABLE",

            retryAllowed: false

        }

    }

    console.log("GESTOR_RENEWAL_STAGE: LOCAL_TRANSACTION")

    const local = sync.synchronizeConfirmedRenewal(
        app,
        proof
    )

    if (

        local.success !== true ||

        local.expiresAt !== proof.expiresAt

    ) {

        throw new Error("LOCAL_SYNC_NOT_CONFIRMED")

    }

    console.log("GESTOR_RENEWAL_STAGE: FINALIZE_SYNC")

    const final = executor.executeSyncProof({

        ...binding,

        operation: "finalize_sync"

    })

    if (

        final.success !== true ||

        final.code !== "RENEWAL_FINALIZED" ||

        final.requestId !== requestId ||

        final.clientId !== clientId ||

        final.planId !== proof.planId ||

        final.expiresAt !== proof.expiresAt ||

        final.synchronized !== true

    ) {

        return {

            success: false,

            code: "RENEWAL_FINALIZATION_PENDING",

            localApplied: true,

            retryAllowed: false

        }

    }

    return {

        success: true,

        code: "XUI_RENEWAL_SYNCHRONIZED",

        requestId: requestId,

        clientId: clientId,

        planId: proof.planId,

        expiresAt: proof.expiresAt,

        isTrial: false,

        synchronized: true,

        retryAllowed: false

    }

}

module.exports = {
    synchronizeRenewal
}
