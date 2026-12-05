function requireCondition(condition, code) {

    if (!condition) {

        throw new Error(code)

    }

}

function synchronizeConfirmedRenewal(app, proof) {

    requireCondition(

        proof &&

        proof.success === true &&

        proof.code === "RENEWAL_SYNC_PROOF_OK" &&

        Number.isSafeInteger(proof.expiresAt) &&

        Number.isSafeInteger(proof.previousExpiry) &&

        proof.expiresAt > proof.previousExpiry &&

        Number.isSafeInteger(proof.confirmedAt) &&

        proof.confirmedAt > 0,

        "INVALID_RENEWAL_PROOF"

    )

    let synchronized = false

    let alreadyApplied = false

    app.runInTransaction((tx) => {

        const client = tx.findRecordById(

            "xui_clients",

            proof.clientId

        )

        const plan = tx.findRecordById(

            "xui_plans",

            proof.planId

        )

        requireCondition(

            client.getString("owner") ===
                proof.ownerId &&

            plan.getString("owner") ===
                proof.ownerId &&

            client.getString("panel") ===
                proof.panelId &&

            plan.getString("panel") ===
                proof.panelId &&

            client.getString("remote_line_id") ===
                proof.remoteLineId &&

            plan.getString("remote_package_id") ===
                client.getString("remote_package_id") &&

            plan.getInt("connections") ===
                client.getInt("connections") &&

            plan.getBool("adult_content") ===
                client.getBool("adult_content") &&

            !plan.getBool("is_test"),

            "CLIENT_OR_PLAN_BINDING_MISMATCH"

        )

        requireCondition(

            client.getBool("enabled") &&

            client.getBool("admin_enabled"),

            "CLIENT_STATE_CHANGED"

        )

        if (

            client.getString("plan") ===
                proof.planId &&

            !client.getBool("is_trial") &&

            client.getInt("expires_epoch") ===
                proof.expiresAt

        ) {

            synchronized = true

            alreadyApplied = true

            return

        }

        requireCondition(

            proof.alreadySynchronized === false &&


            client.getInt("expires_epoch") ===
                proof.previousExpiry,

            "CLIENT_REVISION_CHANGED"

        )

        client.set(

            "plan",

            proof.planId

        )

        client.set(

            "expires_epoch",

            proof.expiresAt

        )

        client.set(

            "is_trial",

            false

        )

        client.set(

            "sync_status",

            "verified"

        )

        client.set(

            "last_sync_at",

            new Date(
                proof.confirmedAt * 1000
            ).toISOString()

        )

        tx.save(client)

        synchronized = true

    })

    requireCondition(

        synchronized,

        "LOCAL_SYNCHRONIZATION_FAILED"

    )

    return {

        success: true,

        code: "XUI_CLIENT_SYNCHRONIZED",

        requestId: proof.requestId,

        clientId: proof.clientId,

        planId: proof.planId,

        expiresAt: proof.expiresAt,

        isTrial: false,

        alreadyApplied: alreadyApplied,

        retryAllowed: false

    }

}

module.exports = {

    synchronizeConfirmedRenewal

}
