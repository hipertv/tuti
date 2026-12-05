migrate((app) => {

    function relation(name, collection, required) {

        return {
            name: name,
            type: "relation",
            collectionId: app.findCollectionByNameOrId(
                collection
            ).id,
            required: required,
            maxSelect: 1,
            cascadeDelete: false
        }

    }

    function text(name, max, required) {

        return {
            name: name,
            type: "text",
            max: max,
            required: required
        }

    }

    const clients = new Collection({

        type: "base",

        name: "xui_clients",

        listRule: null,
        viewRule: null,
        createRule: null,
        updateRule: null,
        deleteRule: null,

        fields: [

            relation("owner", "users", true),

            relation("panel", "xui_panels", true),

            relation("plan", "xui_plans", false),

            relation(
                "trial_request",
                "xui_trial_requests",
                false
            ),

            text("remote_line_id", 10, true),

            text("remote_package_id", 10, true),

            text("username", 128, true),

            text("name", 200, false),

            text("whatsapp", 40, false),

            text("telegram", 100, false),

            text("email", 254, false),

            text("notes", 10000, false),

            text("remote_owner_id", 10, true),

            {
                name: "expires_epoch",
                type: "number",
                required: true,
                onlyInt: true,
                min: 0,
                max: 4102444800
            },

            {
                name: "connections",
                type: "number",
                required: true,
                onlyInt: true,
                min: 1,
                max: 1000
            },

            {
                name: "is_trial",
                type: "bool"
            },

            {
                name: "enabled",
                type: "bool"
            },

            {
                name: "admin_enabled",
                type: "bool"
            },

            {
                name: "adult_content",
                type: "bool"
            },

            {
                name: "notify_expiry",
                type: "bool"
            },

            {
                name: "source",
                type: "select",
                required: true,
                maxSelect: 1,
                values: [
                    "quick_test",
                    "manual_create",
                    "remote_import"
                ]
            },

            {
                name: "sync_status",
                type: "select",
                required: true,
                maxSelect: 1,
                values: [
                    "pending",
                    "verified",
                    "divergent",
                    "remote_missing"
                ]
            },

            text("last_sync_at", 50, false),

            {
                name: "created",
                type: "autodate",
                onCreate: true
            },

            {
                name: "updated",
                type: "autodate",
                onCreate: true,
                onUpdate: true
            }

        ],

        indexes: [

            "CREATE UNIQUE INDEX idx_xui_client_remote ON xui_clients (panel, remote_line_id)",

            "CREATE INDEX idx_xui_client_owner ON xui_clients (owner, expires_epoch)",

            "CREATE INDEX idx_xui_client_trial ON xui_clients (trial_request)"

        ]

    })

    app.save(clients)

    console.log("NATIVE_CLIENTS_SCHEMA_OK")

}, (app) => {

    throw new Error(
        "NATIVE_CLIENTS_DOWN_REQUIRES_REVIEW"
    )

})
