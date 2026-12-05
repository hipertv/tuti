
migrate((app) => {

function importVerifiedClients(app, snapshot) {

    function check(condition, code) {

        if (!condition) {
            throw new Error(code)
        }

    }

    check(

        snapshot &&
        snapshot.version === 1 &&
        snapshot.operation === "read-only" &&
        Array.isArray(snapshot.records) &&
        snapshot.records.length === 2,

        "INVALID_SNAPSHOT"

    )

    const expected = {

        "132": {
            trialId: "4nqa73dtbf2hr8o",
            planId: "d6cz6alh3bnh6v4",
            isTrial: false,
            expiry: 1798927740
        },

        "133": {
            trialId: "ker2xdq20zcayri",
            planId: "2wty1ycg163bh5l",
            isTrial: true,
            expiry: 1796338428
        }

    }

    const collection = app.findCollectionByNameOrId(
        "xui_clients"
    )

    const seen = {}

    const report = {
        inserted: 0,
        preserved: 0
    }

    for (const row of snapshot.records) {

        const target = expected[row.remoteLineId]

        check(
            target && !seen[row.remoteLineId],
            "UNEXPECTED_CLIENT"
        )

        seen[row.remoteLineId] = true

        check(

            row.ownerId === "u4xy37nvq6o4gpz" &&

            row.panelId === "jo7ekywccw5nwsq" &&

            row.trialRequestId === target.trialId &&

            row.planId === target.planId &&

            row.remoteOwnerId === "1" &&

            row.remotePackageId === "1" &&

            row.connections === 1 &&

            row.isTrial === target.isTrial &&

            row.expiresAt === target.expiry &&

            row.enabled === true &&

            row.adminEnabled === true &&

            row.credentialsVerified === true &&

            row.syncStatus === "verified" &&

            typeof row.adultContent === "boolean" &&

            Number.isFinite(Date.parse(row.verifiedAt)) &&

            Date.parse(row.verifiedAt) <= Date.now() + 60000,

            "SNAPSHOT_STATE_MISMATCH"

        )

        const trial = app.findRecordById(
            "xui_trial_requests",
            row.trialRequestId
        )

        check(

            trial.getString("owner") === row.ownerId &&

            trial.getString("panel") === row.panelId &&

            trial.getString("status") === "confirmed" &&

            trial.getString("remote_line_id") === row.remoteLineId &&

            trial.getString("remote_package_id") === row.remotePackageId &&

            trial.getInt("connections") === row.connections,

            "TRIAL_BINDING_MISMATCH"

        )

        const historical = JSON.parse(
            trial.getString("plan_snapshot")
        )

        check(

            historical &&
            historical.cat146 &&

            String(historical.cat146.ownerId) === row.remoteOwnerId &&

            String(historical.cat146.packageId) === row.remotePackageId &&

            historical.cat146.connections === row.connections,

            "HISTORICAL_BINDING_MISMATCH"

        )

        const username = trial.getString(
            "generated_username"
        )

        check(

            /^[A-Za-z0-9]{8,32}$/.test(username),

            "INVALID_NATIVE_USERNAME"

        )

        const plan = app.findRecordById(
            "xui_plans",
            row.planId
        )

        check(

            plan.getString("owner") === row.ownerId &&

            plan.getString("panel") === row.panelId &&

            plan.getString("remote_package_id") === row.remotePackageId &&

            plan.getBool("is_test") === row.isTrial &&

            plan.getBool("adult_content") === row.adultContent &&

            plan.getInt("connections") === row.connections &&

            plan.getString("status") === "active",

            "PLAN_BINDING_MISMATCH"

        )

        const existing = app.findRecordsByFilter(

            "xui_clients",

            "panel = {:panel} && remote_line_id = {:line}",

            "",

            2,

            0,

            {
                panel: row.panelId,
                line: row.remoteLineId
            }

        )

        check(
            existing.length <= 1,
            "DUPLICATE_NATIVE_CLIENT"
        )

        if (existing.length === 1) {

            check(

                existing[0].getString("owner") === row.ownerId &&

                existing[0].getString("trial_request") === row.trialRequestId,

                "NATIVE_OWNERSHIP_CONFLICT"

            )

            report.preserved++

            continue

        }

        const client = new Record(collection)

        client.set("owner", row.ownerId)

        client.set("panel", row.panelId)

        client.set("plan", row.planId)

        client.set("trial_request", row.trialRequestId)

        client.set("remote_line_id", row.remoteLineId)

        client.set("remote_owner_id", row.remoteOwnerId)

        client.set("remote_package_id", row.remotePackageId)

        client.set("username", username)

        client.set("expires_epoch", row.expiresAt)

        client.set("connections", row.connections)

        client.set("is_trial", row.isTrial)

        client.set("enabled", row.enabled)

        client.set("admin_enabled", row.adminEnabled)

        client.set("adult_content", row.adultContent)

        client.set("notify_expiry", false)

        client.set("source", "quick_test")

        client.set("sync_status", "verified")

        client.set("last_sync_at", row.verifiedAt)

        app.save(client)

        report.inserted++

        console.log(
            "NATIVE_CLIENT_IMPORTED_" +
            row.remoteLineId
        )

    }

    check(
        seen["132"] === true &&
        seen["133"] === true,
        "CLIENTS_MISSING"
    )

    return report

}


    const snapshot = {"version":1,"operation":"read-only","records":[{"trialRequestId":"4nqa73dtbf2hr8o","ownerId":"u4xy37nvq6o4gpz","panelId":"jo7ekywccw5nwsq","planId":"d6cz6alh3bnh6v4","remoteLineId":"132","remoteOwnerId":"1","remotePackageId":"1","expiresAt":1798927740,"connections":1,"isTrial":false,"enabled":true,"adminEnabled":true,"adultContent":false,"bouquets":[1,2,3,4,5,6,8],"outputs":[1,2,3],"credentialsVerified":true,"syncStatus":"verified","verifiedAt":"2026-12-02T23:26:32.039Z"},{"trialRequestId":"ker2xdq20zcayri","ownerId":"u4xy37nvq6o4gpz","panelId":"jo7ekywccw5nwsq","planId":"2wty1ycg163bh5l","remoteLineId":"133","remoteOwnerId":"1","remotePackageId":"1","expiresAt":1796338428,"connections":1,"isTrial":true,"enabled":true,"adminEnabled":true,"adultContent":false,"bouquets":[1,2,3,4,5,6,8],"outputs":[1,2,3],"credentialsVerified":true,"syncStatus":"verified","verifiedAt":"2026-12-02T23:26:33.542Z"}]}

    const result = importVerifiedClients(
        app,
        snapshot
    )

    if (
        result.inserted !== 2 ||
        result.preserved !== 0
    ) {
        throw new Error("INITIAL_IMPORT_MISMATCH")
    }

    console.log("NATIVE_IMPORT_COMPLETED")

}, (app) => {

    throw new Error(
        "IMPORT_DOWN_REQUIRES_REVIEW"
    )

})
